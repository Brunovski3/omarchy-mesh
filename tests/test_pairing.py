import socket
import tempfile
import tomllib
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import mesh
import pairing


class PairingTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(mesh, "CONFIG", self.root))

    def test_identity_and_profile(self):
        path, fp = pairing.identity(self.root)
        self.assertEqual((path, fp), pairing.identity(self.root))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertIn("BEGIN PRIVATE_KEY", path.read_text())
        data = tomllib.loads(pairing.configuration(path, "10.0.0.1", "left", fp.hex(":")))
        self.assertEqual(list(data["authorized_fingerprints"]), [fp.hex(":")])
        self.assertTrue(data["clients"][0]["activate_on_startup"])

    def test_exchange(self):
        codes = []
        a, b = socket.socketpair()
        with a, b, ThreadPoolExecutor(2) as pool:
            def confirm(code):
                codes.append(code)
                return True
            left = pool.submit(pairing.exchange, a, bytes(32), confirm)
            right = pairing.exchange(b, bytes([1])*32, confirm)
            self.assertEqual(left.result(), (bytes([1])*32).hex(":"))
            self.assertEqual(right, bytes(32).hex(":"))
        self.assertEqual(codes[0], codes[1])

    def test_reject_self_or_invalid_protocol(self):
        for packet in [pairing.HELLO + bytes(64), b"x"*(len(pairing.HELLO)+64)]:
            a, b = socket.socketpair()
            with a, b:
                a.sendall(packet)
                with self.assertRaises(ValueError):
                    pairing.exchange(b, bytes(32), self.fail)

    def test_denied_or_disconnected(self):
        for accepted in (True, False):
            a, b = socket.socketpair()
            with a, b:
                a.sendall(pairing.HELLO + bytes([1])*64)
                a.shutdown(socket.SHUT_WR)
                if accepted:
                    with self.assertRaises(ConnectionError):
                        pairing.exchange(b, bytes(32), lambda _: True)
                else:
                    self.assertIsNone(pairing.exchange(b, bytes(32), lambda _: False))
        self.assertFalse((self.root / "network.json").exists())

    def test_resume_respects_stop_and_reconnect(self):
        mesh.save_profile("lan", "10.0.0.2", "right")
        mesh.connection.write_atomic(self.root / "resume", "10.0.0.2")
        with patch.object(mesh, "kvm_state", return_value="inactive"), patch.object(mesh, "run"), \
                patch.object(mesh, "devices", return_value={}):
            self.assertTrue(mesh.status(welcome=True)["resume"])
            self.assertNotIn("resume", mesh.status())
            mesh.dispatch("reconnect")
            self.assertNotIn("resume", mesh.status(welcome=True))
            mesh.dispatch("reconnect")
            mesh.dispatch("stop")
            self.assertNotIn("resume", mesh.status(welcome=True))
