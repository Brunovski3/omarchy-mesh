"""On-demand bridge between the Omarchy widget and local desktop tools."""
import fcntl
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from ipaddress import IPv4Address, ip_network
from pathlib import Path
from urllib.parse import urlsplit

import pairing
import connection
import reconciliation

UNIT = "omarchy-mesh-lan-mouse.service"
PLUGIN_ID = "bsantos.mesh"
CATALOG_ORIGIN = "https://github.com/Brunovski3/omarchy-mesh"
UPDATE_INTERVAL = 6 * 60 * 60


def run(*args, timeout=10):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=True).stdout


CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "omarchy-mesh-public"
EDGES = ("right", "left", "top", "bottom")
LAN_RANGES = tuple(ip_network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
TAILNET = ip_network("100.64.0.0/10")
KDE_PROPERTY = ("org.kde.kdeconnect", "/modules/kdeconnect", "org.kde.kdeconnect.daemon", "customDevices")


def valid_ip(mode, address):
    try:
        ip = IPv4Address(address)
    except ValueError:
        return False
    if mode == "tailscale":
        return ip in TAILNET
    return mode == "lan" and any(ip in block for block in LAN_RANGES)


def profile():
    try:
        data = json.loads((CONFIG / "network.json").read_text())
        if (isinstance(data, dict) and data.get("edge") in EDGES
                and isinstance(data.get("ip"), str) and valid_ip(data.get("mode"), data["ip"])):
            return data
    except (OSError, ValueError):
        pass
    return {}


def active_profile():
    selected = profile()
    if selected:
        return selected
    local = connection.local_profile()
    if local.get("edge") in EDGES:
        for mode in ("lan", "tailscale"):
            if valid_ip(mode, local["ip"]):
                return {**local, "mode": mode, "legacy": True}
    return {}


def live_client(address):
    output = run("lan-mouse", "cli", "list", timeout=3)
    matches = []
    for line in output.splitlines():
        match = re.fullmatch(
            r"id (\d+): .* \((left|right|top|bottom)\) active: (true|false), ips: (.+)",
            line.strip(),
        )
        if match and address in re.findall(r"[0-9.]+", match[4]):
            matches.append((match[1], match[2], match[3] == "true"))
    if len(matches) != 1:
        raise ValueError("No unique Lan Mouse client for this IP")
    return matches[0]


def set_live_edge(address, client, edge):
    handle, _, active = client
    run("lan-mouse", "cli", "set-position", handle, edge, timeout=3)
    for attempt in range(5):
        current = live_client(address)
        if current == (handle, edge, active):
            return
        if current == (handle, edge, False) and active:
            run("lan-mouse", "cli", "activate", handle, timeout=3)
        time.sleep(0.08)
    raise ValueError("Lan Mouse did not confirm position")


def ensure_monitor(data, edge):
    if edge != data["edge"]:
        return move_monitor(data, edge)
    state = kvm_state()
    if state == "active" or (state == "external" and data.get("legacy")):
        client = live_client(data["ip"])
        if client[1] != edge:
            set_live_edge(data["ip"], client, edge)
    elif state != "inactive":
        return "checkLayout"
    return "refresh"


def move_monitor(data, edge):
    if not data or edge not in EDGES:
        return "chooseNetwork"
    if edge == data["edge"]:
        return "refresh"
    address = data["ip"]
    state = kvm_state()
    if state == "external" and not data.get("legacy"):
        return "externalActive"
    if state in ("unavailable", "missing"):
        return "checkLayout"
    live = None
    try:
        if state in ("active", "external"):
            live = live_client(address)
            set_live_edge(address, live, edge)
        if data.get("legacy"):
            connection.legacy_edge(address, edge)
        else:
            source = mouse_config(data)
            destination = mouse_config({**data, "edge": edge})
            updated = connection.change_edge(source, address, edge)
            connection.write_atomic(destination, updated)
            save_profile(data["mode"], address, edge)
    except (OSError, ValueError, subprocess.SubprocessError):
        if live:
            try:
                set_live_edge(address, live, live[1])
            except (OSError, ValueError, subprocess.SubprocessError):
                return "checkLayout"
        return "edgeFailed"
    return "refresh"


def mouse_config(data):
    return CONFIG / f'{data["ip"]}-{data["edge"]}.toml'


def save_profile(mode, address, edge):
    if edge not in EDGES or not valid_ip(mode, address):
        raise ValueError("Invalid profile")
    if profile().get("ip") != address:
        (CONFIG / "resume").unlink(missing_ok=True)
    data = {"mode": mode, "ip": address, "edge": edge}
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Keep permissions granted in Lan Mouse local to the selected peer.
    config = mouse_config(data)
    if not config.exists():
        with tempfile.NamedTemporaryFile("w", dir=CONFIG, delete=False) as out:
            out.write(f'[[clients]]\nips = ["{address}"]\nposition = "{edge}"\nactivate_on_startup = true\n')
        os.replace(out.name, config)
    with tempfile.NamedTemporaryFile("w", dir=CONFIG, delete=False) as out:
        json.dump(data, out)
    os.replace(out.name, CONFIG / "network.json")


def tailnet_peers():
    info = json.loads(run("tailscale", "status", "--json", timeout=5))
    if info.get("BackendState") != "Running":
        return {}
    choices = {}
    for peer in (info.get("Peer") or {}).values():
        if not peer.get("Online"):
            continue
        name = re.sub(r"[^\w .-]", "", peer.get("HostName") or "")[:64].lstrip("-")
        for address in peer.get("TailscaleIPs") or []:
            if valid_ip("tailscale", address):
                choices[address] = name or address
        if len(choices) >= 128:
            break
    return choices


def local_addresses():
    try:
        rows = json.loads(connection.run("ip", "-j", "-4", "addr", "show", "up", "scope", "global"))
        addresses = [entry["local"] for row in rows
                     if not row["ifname"].startswith(("lo", "docker", "br-", "veth", "virbr", "tailscale"))
                     for entry in row.get("addr_info", []) if valid_ip("lan", entry.get("local", ""))]
        return list(dict.fromkeys(addresses))[:4]
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        return []


def choose_profile(mode):
    pt = (os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")).startswith("pt")
    def dialog(*args):
        return run("zenity", "--title=Omarchy Mesh", *args, timeout=None).strip()

    if kvm_state() in ("active", "external"):
        return "stopFirst"
    if mode == "tailscale":
        try:
            choices = tailnet_peers()
        except (OSError, subprocess.SubprocessError, ValueError):
            return "tailUnavailable"
        if not choices:
            return "noPeers"
        address = dialog("--list", "--column=IP", "--column=Host", "--width=460",
                         "--print-column=1", *(value for item in choices.items() for value in item))
        if address not in choices:
            return "cancel"
    else:
        prompt = "IPv4 local do outro computador" if pt else "Other computer’s local IPv4 address"
        local = local_addresses()
        if local:
            label = "IP deste computador" if pt else "This computer’s IP"
            prompt = label + "  " + ", ".join(local) + "\n\n" + prompt
        address = dialog("--entry", "--text=" + prompt)
        if address in local or not valid_ip(mode, address):
            return "invalidIp"
    labels = ("Direita", "Esquerda", "Acima", "Abaixo") if pt else ("Right", "Left", "Above", "Below")
    title = "Borda para passar o mouse" if pt else "Screen edge for sharing"
    edge = dialog("--list", "--column=ID", "--column=" + title, "--hide-column=1",
                  "--print-column=1", *(value for item in zip(EDGES, labels) for value in item))
    if edge not in EDGES:
        return "cancel"
    save_profile(mode, address, edge)
    return "refresh"


def add_kde_address(address):
    reply = json.loads(run("busctl", "--user", "--json=short", "get-property", *KDE_PROPERTY))
    addresses = reply.get("data")
    if reply.get("type") != "as" or not isinstance(addresses, list):
        return "failed"
    if address not in addresses:
        run("busctl", "--user", "set-property", *KDE_PROPERTY, "as",
            str(len(addresses) + 1), *addresses, address)
    run("kdeconnect-cli", "--refresh")
    return "addressAdded"


def devices():
    output = run("kdeconnect-cli", "--list-available", "--id-name-only")
    peers = {}
    for line in output.splitlines():
        identifier, _, name = line.partition(" ")
        if re.fullmatch(r"[A-Za-z0-9_]{1,128}", identifier) and name.strip():
            peers[identifier] = name.strip()[:80]
        if len(peers) == 64:
            break
    return peers


def kvm_state():
    if not shutil.which("lan-mouse"):
        return "missing"
    try:
        state = run("systemctl", "--user", "show", UNIT, "-p", "ActiveState", "--value").strip()
    except subprocess.SubprocessError:
        return "unavailable"
    if state in ("active", "activating"):
        return "active"
    if state == "deactivating":
        return "unavailable"
    if subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "lan-mouse"],
                      capture_output=True, timeout=3).returncode == 0:
        return "external"
    return "inactive"


def accent():
    try:
        value = (CONFIG / "accent").read_text().strip()
        if re.fullmatch(r"#[0-9a-fA-F]{6}", value):
            return value.lower()
    except (OSError, ValueError):
        pass
    return ""


def set_accent(value):
    if value == "custom":
        try:
            value = run("zenity", "--color-selection", "--show-palette", "--title=Omarchy Mesh",
                        "--color=" + (accent() or "#70d6c4"), timeout=None).strip()
        except subprocess.CalledProcessError:
            return "cancel"
        rgb = re.fullmatch(r"rgba?\( *(\d{1,3}), *(\d{1,3}), *(\d{1,3})(?:, *[01](?:\.\d+)?)? *\)", value)
        if rgb and max(map(int, rgb.groups())) <= 255:
            value = "#" + "".join(f"{int(c):02x}" for c in rgb.groups())
    if value == "theme":
        (CONFIG / "accent").unlink(missing_ok=True)
    elif re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        connection.write_atomic(CONFIG / "accent", value.lower())
    else:
        return "failed"
    return {"accent": accent()}


def claim_welcome():
    try:
        CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
        (CONFIG / "welcome-shown").touch(mode=0o600, exist_ok=False)
        return True
    except OSError:
        return False


def catalog_checkout():
    root = reconciliation.ROOT
    return (root == Path.home() / ".config/omarchy/plugins" / PLUGIN_ID
            and (root / ".git").is_dir())


def check_catalog():
    if not catalog_checkout() or kvm_state() not in ("inactive", "missing"):
        return "skipped"
    git = ("git", "-C", str(reconciliation.ROOT))
    origin = run(*git, "remote", "get-url", "origin").strip()
    if origin not in (CATALOG_ORIGIN, CATALOG_ORIGIN + ".git") or run(*git, "status", "--porcelain").strip():
        return "skipped"

    head = run(*git, "rev-parse", "HEAD").strip()
    cache = CONFIG / "catalog-check.json"
    last = reconciliation.read(cache)
    now = int(time.time())
    checked = last.get("checked")
    if type(checked) is int and 0 <= now - checked < UPDATE_INTERVAL:
        remote = last.get("remote")
        if not isinstance(remote, str) or not re.fullmatch(r"[a-f0-9]{40}", remote):
            return "skipped"
    else:
        result = run(*git, "ls-remote", "--exit-code", CATALOG_ORIGIN, "HEAD", timeout=15)
        match = re.fullmatch(r"([a-f0-9]{40})\s+HEAD", result.strip())
        if not match:
            return "skipped"
        remote = match[1]
        connection.write_atomic(cache, json.dumps({"checked": now, "remote": remote}))
    return "available" if head != remote else "current"


def status(*, welcome=False):
    result = {"network": active_profile(), "agent": connection.agent_installed(),
              "reconnect": not (CONFIG / "reconnect-off").exists(), "kvm": kvm_state(), "peers": [], "kde": "missing"}
    result["accent"] = accent()
    result["hasTailscale"] = bool(shutil.which("tailscale"))
    result["catalogCheckout"] = catalog_checkout()
    if not result["network"].get("legacy") and not (result["agent"] and not result["network"]):
        address = result["network"].get("ip", "")
        result["setup"] = not address or not (CONFIG / ("paired-" + address)).exists()
    if shutil.which("kdeconnect-cli"):
        try:
            result["peers"] = [
                {"id": key, "name": name, "auto": connection.clip_enabled(key)}
                for key, name in devices().items()
            ]
            result["kde"] = "ready"
        except subprocess.SubprocessError:
            result["kde"] = "unavailable"
    if welcome and not result["network"] and not result["agent"] and claim_welcome():
        result["welcome"] = True
    if welcome and result["network"] and not result["network"].get("legacy") and result["reconnect"]:
        resume = CONFIG / "resume"
        if result["kvm"] == "inactive" and resume.is_file() and resume.read_text() == result["network"]["ip"]:
            result["resume"] = True
    return result


def share(action, target):
    if target not in devices():
        return "offline"
    command = ["kdeconnect-cli", "--device", target]
    if action == "clipboard":
        run(*command, "--send-clipboard")
    elif action == "ping":
        run(*command, "--ping")
    elif action == "file":
        try:
            path = run("zenity", "--file-selection", timeout=None).removesuffix("\n")
        except subprocess.CalledProcessError as error:
            if error.returncode == 1:
                return "cancel"
            raise
        if not Path(path).is_absolute() or not Path(path).is_file():
            return "failed"
        if target not in devices():
            return "offline"
        run(*command, "--share", path)
    elif action == "link":
        link = run("wl-paste", "--no-newline", "--type", "text").strip()
        if len(link) > 4096 or any(char.isspace() for char in link):
            return "invalidLink"
        url = urlsplit(link)
        if url.scheme not in ("http", "https") or not url.hostname or url.username is not None:
            return "invalidLink"
        run(*command, "--share", link)
    else:
        return "failed"
    return "sent"


def pair_syncthing(action):
    pt = (os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")).startswith("pt")
    try:
        run("systemctl", "--user", "start", "syncthing.service")
        config = reconciliation.syncthing_config()
        own_id, _ = reconciliation.syncthing_peers(config)
        if action == "copySyncId":
            subprocess.run(["wl-copy"], input=own_id, text=True, check=True, timeout=5)
            label = "ID deste PC copiado" if pt else "This PC’s ID copied"
            run("zenity", "--info", "--no-markup", "--title=Omarchy Mesh",
                "--text=" + label + "\n\n" + own_id, timeout=None)
            return "syncIdCopied"
        pending = reconciliation.syncthing_request(config, "GET", "/rest/cluster/pending/devices")
        candidates = {}
        if isinstance(pending, dict):
            for identifier, info in pending.items():
                if not reconciliation.device_id(identifier) or identifier == own_id or not isinstance(info, dict):
                    continue
                name = re.sub(r"[^\w .()@-]", "", str(info.get("name") or ""))[:64].lstrip(" -")
                candidates[identifier] = name or identifier
                if len(candidates) == 128:
                    break
        if candidates:
            prompt = ("Selecione só o computador cujo ID você reconhece." if pt
                      else "Select the computer only if you recognize its ID.")
            manual = "Digitar ID manualmente" if pt else "Enter ID manually"
            choices = [value for item in candidates.items() for value in item]
            selected = run("zenity", "--list", "--title=Omarchy Mesh", "--text=" + prompt,
                           "--column=ID", "--column=Device", "--print-column=1", "--width=720",
                           "--", "manual", manual, *choices, timeout=None).strip()
            if selected != "manual" and selected not in candidates:
                return "cancel"
        else:
            selected = "manual"
        if selected == "manual":
            prompt = ("Cole o ID do outro computador copiado no Mesh." if pt
                      else "Paste the other computer’s ID copied in Mesh.")
            entered = run("zenity", "--entry", "--title=Omarchy Mesh", "--text=" + prompt, timeout=None).strip().upper()
        else:
            entered = selected
        if not reconciliation.device_id(entered) or entered == own_id:
            return "invalidSyncId"
        with reconciliation.locked():
            devices = reconciliation.syncthing_request(config, "GET", "/rest/config/devices")
            if not isinstance(devices, list):
                return "syncSetupUnavailable"
            if not any(isinstance(device, dict) and device.get("deviceID") == entered for device in devices):
                reconciliation.syncthing_request(config, "POST", "/rest/config/devices",
                                                {"deviceID": entered, "addresses": ["dynamic"]})
        return "syncPeerAdded"
    except subprocess.CalledProcessError as error:
        if error.cmd and error.cmd[0] == "zenity" and error.returncode == 1:
            return "cancel"
        return "syncSetupUnavailable"
    except (OSError, ValueError, AttributeError, http.client.HTTPException, subprocess.SubprocessError):
        return "syncSetupUnavailable"


def setup_sync(accept=False):
    pt = (os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")).startswith("pt")
    try:
        run("systemctl", "--user", "start", "syncthing.service")
        config = reconciliation.syncthing_config()
        own_id, peers = reconciliation.syncthing_peers(config)
        offers = reconciliation.pending_folders(config, peers) if accept and peers else {}
    except (OSError, ValueError, AttributeError, http.client.HTTPException, subprocess.SubprocessError):
        return "syncSetupUnavailable"
    if not peers:
        return "syncNoPeer"
    if accept and not offers:
        return "syncNoInvite"
    if accept:
        prompt = ("Escolha um convite para aceitar e usar ~/MeshSync." if pt
                  else "Choose an invitation to accept and use ~/MeshSync.")
        choices = {key: peers[peer] for key, (_, peer) in offers.items()}
    else:
        prompt = ("Compartilhe ~/MeshSync só com o PC selecionado." if pt
                  else "Share ~/MeshSync only with the selected computer.")
        choices = peers
    try:
        selected = run("zenity", "--list", "--title=Omarchy Mesh", "--text=" + prompt,
                       "--column=ID", "--column=Device", "--hide-column=1", "--print-column=1",
                       "--width=460", "--", *(value for item in choices.items() for value in item),
                       timeout=None).strip()
    except subprocess.CalledProcessError:
        return "cancel"
    if selected not in choices:
        return "cancel"
    invitation, peer = offers.get(selected, (None, selected))
    try:
        with reconciliation.locked():
            if invitation and (invitation, peer) != reconciliation.pending_folders(config, peers).get(selected):
                return "syncSetupUnavailable"
            if not reconciliation.share_folder(config, own_id, peer, invitation):
                return "syncAlreadyShared"
            connection.write_atomic(reconciliation.sync_flag(), "enabled")
        return "refresh" if invitation else "syncInviteSent"
    except (OSError, ValueError, http.client.HTTPException):
        return "syncSetupUnavailable"


def enroll(mode):
    pt = (os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")).startswith("pt")
    def tr(br, en):
        return br if pt else en

    def wait(message, task):
        with subprocess.Popen(["zenity", "--progress", "--pulsate", "--auto-close",
                               "--title=Omarchy Mesh", "--text=" + message],
                              stdin=subprocess.PIPE, stdout=subprocess.DEVNULL) as progress:
            try:
                result = task(lambda: progress.poll() is None)
                if progress.poll() is not None:
                    raise InterruptedError()
                return result
            finally:
                if progress.poll() is None:
                    progress.terminate()

    if mode not in ("lan", "tailscale") or kvm_state() != "inactive":
        return "stopFirst"
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (CONFIG / "pair.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if mode == "lan":
            rows = json.loads(run("ip", "-j", "-4", "addr", "show", "up", "scope", "global"))
            local = local_addresses()
            nets = {a["local"]: a["broadcast"] for row in rows for a in row.get("addr_info", [])
                    if a.get("local") in local and a.get("broadcast")}
            if not nets:
                return "noPeers"
            message = tr("Procurando outro PC… Abra o Mesh nos dois PCs.",
                         "Looking for another PC… Open Mesh on both computers.")
            peers = wait(message, lambda waiting: pairing.discover(nets, lambda ip: valid_ip(mode, ip), waiting))
        else:
            peers = list(tailnet_peers())
        if not peers:
            return "noPeers"
        peer = peers[0] if len(peers) == 1 else run(
            "zenity", "--list", "--title=Omarchy Mesh", "--column=IP", *peers, timeout=None).strip()
        if peer not in peers:
            return "cancel"
        route = json.loads(run("ip", "-j", "-4", "route", "get", peer))
        local = route[0].get("prefsrc", "") if route else ""
        if not valid_ip(mode, local) or local == peer or (mode == "lan" and local not in nets):
            return "invalidIp"
        cert, own = pairing.identity(CONFIG)
        def approve(code):
            prompt = tr("Confirme apenas se o código for igual nos dois PCs. Este computador poderá controlar seu mouse e teclado. O pareamento substitui a autorização anterior para este IP.",
                        "Confirm only if both PCs show the same code. This computer can control your mouse and keyboard. Pairing replaces prior authorization for this IP.")
            return subprocess.run(["zenity", "--question", "--no-markup", "--default-cancel",
                                   "--title=Omarchy Mesh", "--timeout=90",
                                   "--ok-label=" + tr("Parear", "Pair"),
                                   "--text=" + peer + "\n\n" + code + "\n\n" + prompt],
                                  timeout=95).returncode == 0

        message = tr("Aguardando o Mesh em ", "Waiting for Mesh on ") + peer
        with wait(message, lambda waiting: pairing.connect(local, peer, waiting)) as stream:
            fingerprint = pairing.exchange(stream, own, approve)
        if not fingerprint:
            return "cancel"
        edge = "right" if IPv4Address(local) < IPv4Address(peer) else "left"
        data = {"ip": peer, "edge": edge, "mode": mode}
        with reconciliation.locked():
            if kvm_state() != "inactive":
                return "stopFirst"
            config = mouse_config(data)
            if config.exists():
                connection.write_atomic(config.with_suffix(".toml.bak"), config.read_text())
            connection.write_atomic(config, pairing.configuration(cert, peer, edge, fingerprint))
            save_profile(mode, peer, edge)
            connection.write_atomic(CONFIG / ("paired-" + peer), "done")
        return dispatch("start")


def dispatch(action, target=""):
    if action == "enroll":
        try:
            return enroll(target)
        except InterruptedError:
            return "cancel"
        except subprocess.CalledProcessError as error:
            return "cancel" if error.returncode == 1 and error.cmd[0] == "zenity" else "pairFailed"
        except (OSError, ValueError, subprocess.SubprocessError):
            return "pairFailed"
    if action == "accent":
        return set_accent(target)
    if action == "status":
        return status(welcome=target == "welcome")
    if action == "checkCatalog":
        return check_catalog()
    if action == "catalogUpdate":
        return "skipped"
    if action in ("lan", "tailscale"):
        try:
            return choose_profile(action)
        except subprocess.CalledProcessError as error:
            if error.returncode == 1:
                return "cancel"
            raise
    if action in ("showKey", "trust"):
        pt = (os.getenv("LC_ALL") or os.getenv("LC_MESSAGES") or os.getenv("LANG", "")).startswith("pt")
        if action == "showKey":
            label = "Chave de atualização deste PC" if pt else "This computer’s update key"
            code = reconciliation.fingerprint(reconciliation.public_key())
            run("zenity", "--info", "--no-markup", "--title=Omarchy Mesh", "--text=" + label + "\n" + code, timeout=None)
            return "cancel"
        if not re.fullmatch(r"SHA384:[a-zA-Z0-9+/]{64}", target):
            return "invalidSignature"
        prompt = ("Compare com a chave em Telas no outro PC. Só confirme se forem iguais. "
                  "Esta chave substituirá a anterior e poderá assinar atualizações." if pt else
                  "Compare with the key under Screens on the other computer. Confirm only if identical. "
                  "This key will replace any previous update signer.")
        try:
            run("zenity", "--question", "--no-markup", "--default-cancel", "--title=Omarchy Mesh",
                "--text=" + prompt + "\n\n" + target, timeout=None)
        except subprocess.CalledProcessError:
            return "cancel"
        return reconciliation.trust(target)
    if action == "announce":
        reconciliation.publish_local()
        return "ok"
    if action in ("reconcile", "edge", "upgrade"):
        with reconciliation.locked():
            if action == "upgrade":
                return reconciliation.upgrade(target)
            data = active_profile()
            if action == "edge":
                result = move_monitor(data, target)
                if result == "refresh":
                    state = reconciliation.reconcile({**data, "edge": target}, move_monitor, changed=True)
                    if state["layout"] == "layoutError":
                        return "layoutError"
                return result
            state = reconciliation.reconcile(data, ensure_monitor)
            if reconciliation.enabled() and data:
                try:
                    _, other = reconciliation.pair_files(data)
                    other.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    state["peerPath"] = str(other)
                    state["releasePath"] = str(reconciliation.SHARED / "release.json")
                except (OSError, ValueError, IndexError, KeyError, TypeError, subprocess.SubprocessError):
                    state["layout"] = "layoutError"
            state["syncEnabled"] = reconciliation.sync_flag().is_file()
            state["syncFolderReady"] = reconciliation.folder_ready()
            state.update(reconciliation.update_info())
            state["ip"] = data.get("ip", "")
            return state
    data = active_profile()
    if action in ("finishSetup", "restartSetup"):
        if not data or data.get("legacy"):
            return "chooseNetwork"
        flag = CONFIG / ("paired-" + data["ip"])
        if action == "finishSetup":
            connection.write_atomic(flag, "done")
        else:
            flag.unlink(missing_ok=True)
        return "refresh"
    if action in ("enableSync", "disableSync"):
        with reconciliation.locked():
            if action == "disableSync":
                reconciliation.sync_flag().unlink(missing_ok=True)
            elif not data or not reconciliation.folder_ready():
                return "syncFolderMissing"
            else:
                connection.write_atomic(reconciliation.sync_flag(), "enabled")
        return "refresh"
    if action in ("copySyncId", "pairSyncPeer"):
        return pair_syncthing(action)
    if action in ("shareSync", "acceptSync"):
        return setup_sync(accept=action == "acceptSync") if data else "chooseNetwork"
    if action == "openSyncManager":
        run("syncthing", "browser")
        return "cancel"
    if action == "syncSetup":
        run("systemctl", "--user", "start", "syncthing.service")
        run("syncthing", "browser")
        return "syncHelp"
    if action == "reconnect":
        flag = CONFIG / "reconnect-off"
        if flag.exists():
            flag.unlink()
        else:
            connection.write_atomic(flag, "off")
        return "refresh"
    if action in ("probe", "watch"):
        if not data:
            return {}
        enabled = action == "watch" and not (CONFIG / "reconnect-off").exists()
        return connection.monitor(data, UNIT, kvm_state() == "active", data.get("legacy"), enabled)
    if action in ("autoOn", "autoOff"):
        if target not in devices():
            return "offline"
        connection.set_clipboard(target, action == "autoOn")
        return "refresh"
    if action == "agentProfile" and connection.agent_installed():
        if kvm_state() in ("active", "external"):
            return "stopFirst"
        (CONFIG / "network.json").unlink(missing_ok=True)
        return "refresh"
    if action in ("start", "configure", "addAddress") and not data:
        return "chooseNetwork"
    if data.get("legacy") and action in ("start", "stop"):
        run(connection.AGENT, "kvm", "on" if action == "start" else "off", timeout=12)
        return "refresh"
    if action == "addAddress":
        return add_kde_address(data["ip"])
    if action in ("configure", "start") and not mouse_config(data).is_file():
        return "chooseNetwork"
    if action == "start":
        if data["mode"] == "tailscale":
            try:
                if data["ip"] not in tailnet_peers():
                    return "offline"
            except (OSError, subprocess.SubprocessError, ValueError):
                return "tailUnavailable"
        if kvm_state() != "inactive":
            return "refresh"
        run("systemd-run", "--user", "--collect", "--unit=" + UNIT,
            "--property=Type=exec", "--property=Restart=on-failure", "--property=RestartSec=5s", shutil.which("lan-mouse"), "--config", str(mouse_config(data)), "daemon")
        if (CONFIG / "mesh.pem").is_file() and "cert_path =" in mouse_config(data).read_text():
            connection.write_atomic(CONFIG / "resume", data["ip"])
        return "refresh"
    if action == "stop":
        (CONFIG / "resume").unlink(missing_ok=True)
        run("systemctl", "--user", "stop", UNIT)
        return "refresh"
    if action in ("pair", "configure"):
        if action == "configure" and kvm_state() == "external":
            return "externalActive"
        command = ["kdeconnect-app"] if action == "pair" else ["lan-mouse", "--config", str(mouse_config(data))]
        subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return "cancel"
    return share(action, target)


if __name__ == "__main__":
    try:
        print(json.dumps(dispatch(*sys.argv[1:])))
    except FileNotFoundError:
        print(json.dumps("missingTool"))
    except (OSError, subprocess.SubprocessError, ValueError):
        print(json.dumps("failed"))
