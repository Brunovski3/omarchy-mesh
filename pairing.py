"""Temporary, interactive discovery and Lan Mouse enrollment. No background listener."""
import hashlib
import ipaddress
import json
import secrets
import socket
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

PORT = 42429
HELLO = b"OmarchyMesh/1"
WAIT = 90


def identity(folder):
    """Keep the Mesh identity separate from any standalone Lan Mouse installation."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / "mesh.pem"
    if not path.exists():
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            key, cert = Path(tmp)/"key", Path(tmp)/"cert"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "ec",
                            "-pkeyopt", "ec_paramgen_curve:P-256", "-noenc",
                            "-subj", "/CN=Mesh", "-days", "3650",
                            "-keyout", key, "-out", cert], check=True, timeout=10,
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            pem = Path(tmp)/"identity"
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            # webrtc-dtls requires PRIVATE_KEY instead of OpenSSL's PRIVATE KEY.
            pem.write_bytes(key.read_bytes().replace(b"PRIVATE KEY", b"PRIVATE_KEY") + cert.read_bytes())
            pem.chmod(0o600)
            try:
                path.hardlink_to(pem)
            except FileExistsError:
                pass
    cert = path.read_text().split("-----BEGIN CERTIFICATE-----", 1)
    if len(cert) != 2:
        raise ValueError("Missing certificate")
    der = ssl.PEM_cert_to_DER_cert("-----BEGIN CERTIFICATE-----" + cert[1])
    return path, hashlib.sha256(der).digest()


def discover(local, allowed, waiting):
    # Broadcast only on interfaces with a private address and an IPv4 broadcast.
    found = set()
    deadline = time.monotonic() + WAIT
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.bind(("", PORT))
        sock.settimeout(0.25)
        send_at = 0
        while time.monotonic() < deadline and waiting():
            if time.monotonic() >= send_at:
                for broadcast in local.values():
                    sock.sendto(HELLO, (broadcast, PORT))
                send_at = time.monotonic() + 1
            try:
                packet, (ip, port) = sock.recvfrom(64)
            except socket.timeout:
                continue
            if port != PORT or ip in local or not allowed(ip):
                continue
            if packet == HELLO:
                sock.sendto(HELLO + b"!", (ip, port))
            if packet in (HELLO, HELLO + b"!") and len(found) < 32:
                if not found:
                    deadline = min(deadline, time.monotonic() + 2)
                found.add(ip)
    return sorted(found)


def connect(local, peer, waiting):
    end = time.monotonic() + WAIT
    if ipaddress.IPv4Address(local) < ipaddress.IPv4Address(peer):
        with socket.create_server((local, PORT)) as server:
            server.settimeout(0.4)
            while time.monotonic() < end and waiting():
                try:
                    stream, sender = server.accept()
                except socket.timeout:
                    continue
                if sender[0] == peer:
                    return stream
                stream.close()
    else:
        while time.monotonic() < end and waiting():
            try:
                return socket.create_connection((peer, PORT), 1, (local, 0))
            except OSError:
                time.sleep(0.4)
    raise TimeoutError("Peer unavailable")


def receive(stream, size):
    data = bytearray()
    while len(data) < size:
        chunk = stream.recv(size - len(data))
        if not chunk:
            raise ConnectionError("Pairing cancelled")
        data.extend(chunk)
    return bytes(data)


def exchange(stream, fingerprint, approve):
    """Compare both public identities out of band before granting input access."""
    stream.settimeout(8)
    mine = HELLO + fingerprint + secrets.token_bytes(32)
    stream.sendall(mine)
    other = receive(stream, len(mine))
    remote = other[len(HELLO):len(HELLO)+32]
    if not other.startswith(HELLO) or remote == fingerprint:
        raise ValueError("Invalid peer")
    digest = hashlib.sha256(b"".join(sorted((mine, other)))).hexdigest()[:24].upper()
    code = " ".join(digest[i:i+4] for i in range(0, len(digest), 4))
    if not approve(code):
        return None
    stream.settimeout(WAIT + 5)
    stream.sendall(b"OK")
    if receive(stream, 2) != b"OK":
        return None
    return remote.hex(":")


def configuration(cert, peer, edge, fingerprint):
    return (f'cert_path = {json.dumps(str(cert), ensure_ascii=False)}\n'
            f'[[clients]]\nips = ["{peer}"]\nposition = "{edge}"\n'
            'activate_on_startup = true\n\n[authorized_fingerprints]\n'
            f'"{fingerprint}" = "Mesh {peer}"\n')
