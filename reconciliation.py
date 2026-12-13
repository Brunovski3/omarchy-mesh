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
import xml.etree.ElementTree as ET
from urllib.parse import urlencode
from contextlib import contextmanager
from ipaddress import IPv4Address
from pathlib import Path

import connection

ROOT = Path(__file__).resolve().parent
DEDICATED = Path.home() / "MeshSync"
WORK = Path(os.environ.get("OMARCHY_MESH_SHARED") or
            (DEDICATED if (DEDICATED / ".stfolder").is_dir() else Path.home() / "Work"))
SHARED = WORK / ".omarchy-mesh-sync"
OPPOSITE = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
FILES = ("Panel.qml", "MeshPanel.qml", "LayoutEditor.qml", "Service.qml", "mesh.py",
         "connection.py", "reconciliation.py", "install.sh", "manifest.json", "i18n/en.json", "i18n/pt-BR.json")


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


def enabled():
    return (WORK / ".stfolder").is_dir() or bool(os.environ.get("OMARCHY_MESH_SHARED"))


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
    paths = (folder / "a.json", folder / "b.json")
    return paths if local < peer else paths[::-1]


def record(path):
    item = read(path)
    if (item.get("edge") not in tuple(OPPOSITE) or not version(item.get("version"))
            or type(item.get("seq")) is not int or not 0 <= item["seq"] < 2**60
            or item.get("owner") not in ("a", "b")):
        return {}
    return item


def scan_file(path):
    """Hint only the changed Mesh file to a local Syncthing. Its watcher is the fallback."""
    if path.name not in ("a.json", "b.json", "release.json") or not path.is_relative_to(SHARED):
        return False
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    configs = (state / "syncthing/config.xml", connection.BASE / "syncthing/config.xml")
    try:
        config = next((p for p in configs if p.is_file()), None)
        if not config:
            return False
        root = ET.parse(config).getroot()
        folder = next((f for f in root.findall("folder") if f.get("path")
                       and Path(f.get("path")).expanduser().resolve() == WORK.resolve()), None)
        if (folder is None or not folder.get("id", "").strip() or folder.findtext("paused") == "true"
                or folder.get("type") != "sendreceive"):
            return False
        gui = root.find("gui")
        if gui is None or gui.get("enabled") == "false" or gui.get("tls") == "true":
            return False
        key = gui.findtext("apikey")
        address = re.fullmatch(r"127[.]0[.]0[.]1:([0-9]{1,5})", gui.findtext("address") or "")
        if not key or not address or not 0 < int(address[1]) <= 65535:
            return False
        query = urlencode({"folder": folder.get("id"), "sub": str(path.relative_to(WORK))})
        client = http.client.HTTPConnection("127.0.0.1", int(address[1]), timeout=1)
        try:
            client.request("POST", "/rest/db/scan?" + query, headers={"X-API-Key": key})
            return client.getresponse().status == 200
        finally:
            client.close()
    except (ET.ParseError, OSError, ValueError, http.client.HTTPException):
        return False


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
            return {"layout": "layoutError", "peerVersion": peer.get("version", "")}
        local["version"] = installed()
        write_shared(mine, local)
        confirmed = bool(peer and peer["seq"] == local["seq"] and peer["owner"] == local["owner"]
                         and peer["edge"] == OPPOSITE[local["edge"]])
        return {"layout": "aligned" if confirmed else "pending", "edge": local["edge"],
                "peerVersion": peer.get("version", "")}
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
