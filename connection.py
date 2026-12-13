"""Local integrations for Mesh. No clipboard payloads pass through this module."""
import configparser
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import tomllib

BASE = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
AGENT = Path.home() / ".local/bin/omarchy-mesh"
LEGACY = Path.home() / ".config/omarchy-mesh"


def run(*args, timeout=5):
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=timeout).stdout


def write_atomic(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as stream:
        stream.write(text)
    os.replace(stream.name, path)


def agent_installed():
    return AGENT.is_file() and (LEGACY / "config.json").is_file()


def local_profile():
    if not agent_installed():
        return {}
    try:
        config = tomllib.loads((BASE / "lan-mouse/config.toml").read_text())
        client = config["clients"][0]
        return {"ip": client["ips"][0], "edge": client["position"]}
    except (IndexError, KeyError, OSError, ValueError, TypeError):
        return {}


def change_edge(path, address, edge):
    source = path.read_text()
    config = tomllib.loads(source)
    clients = config.get("clients", [])
    if len(clients) != 1 or address not in clients[0].get("ips", []):
        raise ValueError("Ambiguous Lan Mouse client")
    updated, count = re.subn(r'(?m)^(\s*position\s*=\s*)["\x27]\w+["\x27]',
                             lambda match: match[1] + json.dumps(edge), source)
    if count != 1 or tomllib.loads(updated)["clients"][0]["position"] != edge:
        raise ValueError("Invalid Lan Mouse layout")
    return updated


def legacy_edge(address, edge):
    path = LEGACY / "config.json"
    data = json.loads(path.read_text())
    desktops = [item for item in data["devices"] if item.get("role") in ("desktop", "laptop")]
    if len(desktops) != 2 or sum(item["ip"] == address for item in desktops) != 1:
        raise ValueError("Ambiguous desktop")
    local = next(item for item in desktops if item["ip"] != address)
    local["kvmEdge"] = edge
    mouse = BASE / "lan-mouse/config.toml"
    updated = change_edge(mouse, address, edge)
    previous = path.read_text()
    write_atomic(path, json.dumps(data, indent=2) + "\n")
    try:
        write_atomic(mouse, updated)
    except OSError:
        write_atomic(path, previous)
        raise


def clip_path(device):
    if not re.fullmatch(r"[A-Za-z0-9_]{1,128}", device):
        raise ValueError("Invalid device ID")
    return BASE / "kdeconnect" / device / "kdeconnect_clipboard/config"


def clip_enabled(device):
    config = configparser.ConfigParser(interpolation=None, strict=False)
    try:
        config.read(clip_path(device))
        default = config.getboolean("General", "sendUnknown", fallback=True)
        return config.getboolean("General", "autoShare", fallback=default)
    except (ValueError, configparser.Error):
        return None


def set_clipboard(device, enabled):
    path = clip_path(device)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    command = ["kwriteconfig6", "--file", str(path), "--group", "General", "--key"]
    if enabled:
        run(*command, "sendPassword", "--type", "bool", "false")
    run(*command, "autoShare", "--type", "bool", str(enabled).lower())
    run("busctl", "--user", "emit", f"/kdeconnect/{device}/kdeconnect_clipboard",
        "org.kde.kdeconnect.config", "configChanged")


def latency(address):
    try:
        output = subprocess.run(["ping", "-n", "-c", "1", "-W", "1", address],
                                env={**os.environ, "LC_ALL": "C"}, check=True,
                                capture_output=True, text=True, timeout=2).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"time[=<]([0-9.]+) ms", output)
    return round(float(match[1]), 1) if match else None


def observe(state, address, milliseconds, suspended, now):
    if state.get("ip") != address:
        state = {"ip": address}
    lost = state.get("lost", 0)
    if suspended or (lost >= 2 and milliseconds is not None):
        state["pending"] = True
        state["kvmRestored"] = False
        state["attempts"] = 0
        state["retry"] = now
    state["lost"] = min(2, lost + 1) if milliseconds is None else 0
    return state


def monitor(data, unit, managed, legacy, reconnect):
    address = data["ip"]
    milliseconds = latency(address)
    result = {"ms": milliseconds, "ip": address}
    if not reconnect:
        return result
    folder = Path(os.environ["XDG_RUNTIME_DIR"]) / "omarchy-mesh"
    folder.mkdir(mode=0o700, exist_ok=True)
    path = folder / "watch.json"
    with (folder / "watch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            state = json.loads(path.read_text())
        except (OSError, ValueError):
            state = {}
        now = time.clock_gettime(time.CLOCK_BOOTTIME)
        offset = now - time.monotonic()
        resumed = offset - state.get("offset", offset) > 1
        state = observe(state, address, milliseconds, resumed, now)
        state["offset"] = offset
        if state.get("pending") and now >= state["retry"]:
            try:
                if legacy and not state.get("kvmRestored"):
                    saved = json.loads((LEGACY / "state.json").read_text())
                    if saved.get("kvmEnabled"):
                        run(AGENT, "kvm", "on", timeout=10)
                elif managed and not state.get("kvmRestored"):
                    run("systemctl", "--user", "try-restart", unit)
                state["kvmRestored"] = True
                run("kdeconnect-cli", "--refresh", timeout=6)
                state["pending"] = False
            except (OSError, ValueError, subprocess.SubprocessError):
                state["attempts"] += 1
                state["pending"] = state["attempts"] < 5
                state["retry"] = now + min(60, 5 * 2 ** state["attempts"])
                result["failed"] = True
        result["retrying"] = state.get("pending", False)
        write_atomic(path, json.dumps(state))
    return result
