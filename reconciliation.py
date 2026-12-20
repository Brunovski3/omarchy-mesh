"""Converge two Mesh installations through their trusted Syncthing folder."""
import base64
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from contextlib import contextmanager
from ipaddress import IPv4Address
from pathlib import Path

import connection

ROOT = Path(__file__).resolve().parent
WORK = Path.home() / "MeshSync"
SHARED = WORK / ".omarchy-mesh-sync"
OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
FILES = ("Panel.qml", "MeshPanel.qml", "LayoutEditor.qml", "Service.qml", "mesh.py",
         "connection.py", "pairing.py", "reconciliation.py", "install.sh", "manifest.json", "i18n/en.json", "i18n/pt-BR.json")


def read(path):
    try:
        if path.is_symlink() or path.stat().st_size > (16384 if path.name == "release.json" else 8192):
            return {}
        value = json.loads(path.read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def version(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}", value):
        return tuple(map(int, value.split(".")))
    return ()


def installed():
    return read(ROOT / "manifest.json").get("version", "")


def running_ui():
    value = os.getenv("MESH_UI_VERSION")
    if value is None:
        # An older panel can still be loaded after the Python files update.
        try:
            value = connection.run("omarchy-shell", "bsantos.mesh", "uiVersion", timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    return value if version(value) else ""


def sync_flag():
    return connection.BASE / "omarchy-mesh-public" / "sync-enabled"


def folder_ready():
    return (not WORK.is_symlink() and not SHARED.is_symlink()
            and (WORK / ".stfolder").is_dir() and not (WORK / ".stfolder").is_symlink())


def enabled():
    return sync_flag().is_file() and folder_ready()


@contextmanager
def locked():
    folder = connection.BASE / "omarchy-mesh-public"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / "layout.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def addresses(data):
    remote = IPv4Address(data["ip"])
    if data.get("legacy"):
        desktops = [item["ip"] for item in read(connection.LEGACY / "config.json").get("devices", [])
                    if item.get("role") in ("desktop", "laptop") and item.get("ip") != str(remote)]
        if len(desktops) == 1:
            return IPv4Address(desktops[0]), remote
    route = json.loads(connection.run("ip", "-j", "route", "get", str(remote)))
    return IPv4Address(route[0]["prefsrc"]), remote


def pair_files(data):
    local, peer = addresses(data)
    if local == peer or local.is_loopback:
        raise ValueError("No distinct local address")
    key = hashlib.sha256(b"".join(ip.packed for ip in sorted((local, peer)))).hexdigest()[:24]
    folder = SHARED / key
    if folder.is_symlink():
        raise ValueError("Linked Mesh sync directory")
    paths = (folder / "a.json", folder / "b.json")
    return paths if local < peer else paths[::-1]


def record(path):
    item = read(path)
    if (item.get("edge") not in tuple(OPPOSITE) or not version(item.get("version"))
            or type(item.get("seq")) is not int or not 0 <= item["seq"] < 2**60
            or item.get("owner") not in ("a", "b")):
        return {}
    return item


def syncthing_config():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    configs = (state / "syncthing/config.xml", connection.BASE / "syncthing/config.xml")
    try:
        config = next(p for p in configs if p.is_file())
        return ET.parse(config).getroot()
    except (StopIteration, ET.ParseError, OSError) as error:
        raise ValueError("Syncthing configuration unavailable") from error


def syncthing_request(config, method, path, payload=None):
    gui = config.find("gui")
    if gui is None or gui.get("enabled") == "false" or gui.get("tls") == "true":
        raise ValueError("Local HTTP GUI unavailable")
    key = gui.findtext("apikey")
    address = re.fullmatch(r"127[.]0[.]0[.]1:([0-9]{1,5})", gui.findtext("address") or "")
    if not key or not address or not 0 < int(address[1]) <= 65535:
        raise ValueError("Local HTTP GUI unavailable")
    headers = {"X-API-Key": key}
    body = None
    if payload is not None:
        body = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    client = http.client.HTTPConnection("127.0.0.1", int(address[1]), timeout=2)
    try:
        if body is None:
            client.request(method, path, headers=headers)
        else:
            client.request(method, path, body=body, headers=headers)
        response = client.getresponse()
        if not 200 <= response.status < 300:
            raise ValueError("Syncthing request failed")
        if method != "GET":
            return None
        raw = response.read(262145)
        if len(raw) > 262144:
            raise ValueError("Syncthing response too large")
        return json.loads(raw)
    finally:
        client.close()


def scan_file(path):
    """Hint only the changed Mesh file to a local Syncthing. Its watcher is the fallback."""
    if path.name not in ("a.json", "b.json", "release.json") or not path.is_relative_to(SHARED):
        return False
    try:
        config = syncthing_config()
        folder = next((f for f in config.findall("folder") if f.get("path")
                       and Path(f.get("path")).expanduser().resolve() == WORK.resolve()), None)
        if (folder is None or not folder.get("id", "").strip() or folder.findtext("paused") == "true"
                or folder.get("type") != "sendreceive"):
            return False
        query = urlencode({"folder": folder.get("id"), "sub": str(path.relative_to(WORK))})
        syncthing_request(config, "POST", "/rest/db/scan?" + query)
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False


def device_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Z2-7]{7}(?:-[A-Z2-7]{7}){7}", value))


def syncthing_peers(config):
    status = syncthing_request(config, "GET", "/rest/system/status")
    own_id = status.get("myID")
    if not device_id(own_id):
        raise ValueError("Unknown local Syncthing ID")
    peers = {}
    for device in config.findall("device"):
        identifier = device.get("id")
        if not device_id(identifier) or identifier == own_id or device.findtext("paused") == "true":
            continue
        name = re.sub(r"[^\w .()@-]", "", device.get("name") or "")[:64].lstrip(" -")
        peers[identifier] = name or identifier
        if len(peers) == 128:
            break
    return own_id, peers


def pending_folders(config, peers):
    pending = syncthing_request(config, "GET", "/rest/cluster/pending/folders")
    if not isinstance(pending, dict):
        return {}
    result = {}
    for identifier, record in pending.items():
        if not re.fullmatch(r"omarchy-mesh-[a-f0-9]{16}", identifier) or not isinstance(record, dict):
            continue
        offers = record.get("offeredBy")
        if not isinstance(offers, dict):
            continue
        for peer_id, offer in offers.items():
            if (peer_id in peers and isinstance(offer, dict) and offer.get("label") == "MeshSync"
                    and not offer.get("receiveEncrypted") and not offer.get("remoteEncrypted")):
                result[identifier + ":" + peer_id] = (identifier, peer_id)
                if len(result) == 128:
                    return result
    return result


def share_folder(config, own_id, peer_id, invitation=None):
    if not device_id(own_id) or not device_id(peer_id) or own_id == peer_id:
        raise ValueError("Invalid Syncthing devices")
    if WORK.is_symlink() or SHARED.is_symlink():
        raise ValueError("Linked sync directory")
    folders = syncthing_request(config, "GET", "/rest/config/folders")
    if not isinstance(folders, list):
        raise ValueError("Invalid Syncthing folders")
    if invitation and any(isinstance(f, dict) and f.get("id") == invitation for f in folders):
        return False
    if any(Path(f["path"]).expanduser().resolve() == WORK.resolve()
           for f in folders if isinstance(f, dict) and isinstance(f.get("path"), str) and f["path"]):
        return False
    if WORK.exists() and (not WORK.is_dir() or any(WORK.iterdir())):
        raise ValueError("MeshSync already contains files")
    if invitation is not None and not re.fullmatch(r"omarchy-mesh-[a-f0-9]{16}", invitation):
        raise ValueError("Invalid MeshSync invitation")
    folder = {
        "id": invitation or "omarchy-mesh-" + uuid.uuid4().hex[:16],
        "label": "MeshSync",
        "path": str(WORK),
        "filesystemType": "basic",
        "type": "sendreceive",
        "devices": [{"deviceID": own_id}, {"deviceID": peer_id}],
        "fsWatcherEnabled": True,
        "rescanIntervalS": 3600,
        "markerName": ".stfolder",
    }
    syncthing_request(config, "POST", "/rest/config/folders", folder)
    return True


def write_shared(path, item):
    if read(path) == item:
        return
    connection.write_atomic(path, json.dumps(item))
    scan_file(path)


def reconcile(data, apply, changed=False):
    """Each host writes only its own file. Equal counters use the same tie-break on both."""
    if not enabled() or not data:
        return {"layout": "unlinked"}
    try:
        mine, other = pair_files(data)
        local, peer = record(mine), record(other)
        ui = running_ui()
        # Keep version readable by older widgets. Only a matching uiVersion
        # confirms the value came from a loaded panel rather than a manifest.
        reported = {"version": ui or installed(), "uiVersion": ui}
        peer_ui = peer.get("uiVersion", "")
        if peer_ui != peer.get("version"):
            peer_ui = ""
        state = {"peerVersion": peer_ui, "peerVersionUnknown": bool(peer and not peer_ui),
                 "peerBehind": bool(ui and peer_ui and version(peer_ui) < version(ui))}
        previous = local.copy()
        edge = data["edge"]
        if not local:
            local = {"seq": 0, "owner": mine.stem, "edge": edge}
        if changed:
            local.update(seq=max(local["seq"], peer.get("seq", 0)) + 1, owner=mine.stem, edge=edge)
        if peer:
            def rank(item):
                # Prefer a pre-existing vertical layout at first migration.
                return item["seq"], item["edge"] in ("top", "bottom"), item["owner"]
            if rank(peer) > rank(local):
                desired = OPPOSITE[peer["edge"]]
                local.update(seq=peer["seq"], owner=peer["owner"], edge=desired)
        if not changed and apply(data, local["edge"]) != "refresh":
            if previous:
                write_shared(mine, {**previous, **reported})
            return {**state, "layout": "layoutError"}
        local.update(reported)
        write_shared(mine, local)
        confirmed = bool(peer and peer["seq"] == local["seq"] and peer["owner"] == local["owner"]
                         and peer["edge"] == OPPOSITE[local["edge"]])
        return {**state, "layout": "aligned" if confirmed else "pending", "edge": local["edge"]}
    except (OSError, ValueError, TypeError, IndexError, KeyError, subprocess.SubprocessError):
        return {"layout": "layoutError"}


def checksums(folder):
    return {name: hashlib.sha384((folder / name).read_bytes()).hexdigest() for name in FILES}


def key_dir():
    folder = connection.BASE / "omarchy-mesh-public" / "signing"
    if folder.resolve().is_relative_to(WORK.resolve()):
        raise ValueError("Keep signing keys outside the shared folder")
    return folder


def private_key():
    folder = key_dir()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    key = folder / "device-ml-dsa-65.pem"
    if not key.exists():
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            candidate = Path(temp) / "key.pem"
            connection.run("openssl", "genpkey", "-algorithm", "ML-DSA-65", "-out", str(candidate))
            candidate.chmod(0o600)
            try:
                os.link(candidate, key)
            except FileExistsError:
                pass
    return key


def public_key():
    result = subprocess.run(["openssl", "pkey", "-in", private_key(), "-pubout", "-outform", "DER"],
                            capture_output=True, timeout=5, check=True)
    return base64.b64encode(result.stdout).decode("ascii")


def decode_key(key):
    if not isinstance(key, str) or len(key) != 2632:
        return b""
    try:
        der = base64.b64decode(key, validate=True)
    except ValueError:
        return b""
    # Canonical SPKI header for an ML-DSA-65 public key (OID 2.16.840.1.101.3.4.3.18).
    header = bytes.fromhex("308207b2300b0609608648016503040312038207a100")
    if len(der) == 1974 and der.startswith(header):
        return der
    return b""


def fingerprint(key):
    der = decode_key(key)
    if not der:
        return ""
    return "SHA384:" + base64.b64encode(hashlib.sha384(der).digest()).decode("ascii")


def payload(release):
    data = {k: release.get(k) for k in ("version", "files", "signer")}
    return b"bsantos.mesh.release.mldsa65.v1\0" + json.dumps(
        data, sort_keys=True, separators=(",", ":")).encode()


def verified(release):
    key = decode_key(release.get("signer"))
    signature = release.get("signature")
    if not key or not isinstance(signature, str) or len(signature) != 4412:
        return False
    try:
        raw_signature = base64.b64decode(signature, validate=True)
        if len(raw_signature) != 3309:
            return False
        with tempfile.TemporaryDirectory() as tmp:
            public = Path(tmp) / "pub.der"
            sig = Path(tmp) / "signature"
            message = Path(tmp) / "message"
            public.write_bytes(key)
            sig.write_bytes(raw_signature)
            message.write_bytes(payload(release))
            connection.run("openssl", "pkeyutl", "-verify", "-rawin", "-pubin",
                           "-keyform", "DER", "-inkey", str(public), "-in", str(message),
                           "-sigfile", str(sig))
        return True
    except (OSError, subprocess.SubprocessError, ValueError):
        return False


def publish_local():
    if not enabled():
        return
    path = SHARED / "release.json"
    if version(installed()) <= version(read(path).get("version")):
        return
    release = {"version": installed(), "files": checksums(ROOT), "signer": public_key()}
    with tempfile.TemporaryDirectory() as tmp:
        message = Path(tmp) / "message"
        message.write_bytes(payload(release))
        signed = subprocess.run(["openssl", "pkeyutl", "-sign", "-rawin", "-inkey",
                                 private_key(), "-in", message],
                                capture_output=True, timeout=5, check=True)
    release["signature"] = base64.b64encode(signed.stdout).decode("ascii")
    if not verified(release):
        raise ValueError("Invalid release signature")
    write_shared(path, release)


def trusted(release):
    pin = read(key_dir() / "trusted.json").get("fingerprint")
    return bool(pin and pin == fingerprint(release.get("signer")) and verified(release))


def trust(expected):
    release = read(SHARED / "release.json")
    if not expected or expected != fingerprint(release.get("signer")) or not verified(release):
        return "invalidSignature"
    connection.write_atomic(key_dir() / "trusted.json", json.dumps({"fingerprint": expected}))
    return "refresh"


def update_info():
    if not enabled():
        return {}
    release = read(SHARED / "release.json")
    if version(release.get("version")) <= version(installed()):
        return {}
    try:
        if (ROOT / ".git").exists():
            return {"updateIssue": "manualUpdate"}
        if not verified(release):
            return {"updateIssue": "invalidSignature"}
        if release.get("files") != checksums(WORK / "omarchy-mesh-public"):
            return {"updateIssue": "waitingFiles"}
        signer = fingerprint(release["signer"])
        if read(key_dir() / "trusted.json").get("fingerprint") != signer:
            return {"signer": signer}
        return {"update": release["version"]}
    except (OSError, ValueError):
        return {"updateIssue": "waitingFiles"}


def available():
    return update_info().get("update", "")


def upgrade(requested):
    # Run only after a local click. Never launch scripts from the shared directory.
    if not requested or requested != available():
        return "waitingFiles"
    if ROOT != connection.BASE / "omarchy/plugins/bsantos.mesh" or (ROOT / ".git").exists():
        return "manualUpdate"
    release = read(SHARED / "release.json")
    if not trusted(release):
        return "invalidSignature"
    stage = Path(tempfile.mkdtemp(prefix=".mesh-install.", dir=ROOT.parents[1]))
    swapped = False
    try:
        for name in FILES:
            target = stage / name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(WORK / "omarchy-mesh-public" / name, target)
        manifest = read(stage / "manifest.json")
        if (manifest.get("id") != "bsantos.mesh" or manifest.get("version") != requested
                or release.get("version") != requested or checksums(stage) != release.get("files")):
            return "waitingFiles"
        connection.run("omarchy", "plugin", "validate", str(stage))
        connection.run("mv", "--exchange", "-T", str(stage), str(ROOT))
        swapped = True
        try:
            connection.run("omarchy-shell", "shell", "reloadPlugins", timeout=15)
        except (OSError, subprocess.SubprocessError):
            connection.run("mv", "--exchange", "-T", str(stage), str(ROOT))
            swapped = False
            raise
        return "refresh"
    finally:
        if not swapped:
            shutil.rmtree(stage, ignore_errors=True)
