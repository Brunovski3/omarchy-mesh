import json
import os
from pathlib import Path
import subprocess
import tempfile
import tomllib
import unittest
from unittest.mock import patch

import connection
import mesh


class IntegrationTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(folder)
        self.enterContext(patch.object(mesh.reconciliation, "enabled", return_value=False))
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=folder))
        self.enterContext(patch.object(mesh, "CONFIG", self.base / "profiles"))
        self.enterContext(patch.object(connection, "BASE", self.base))
        self.enterContext(patch.object(connection, "LEGACY", self.base / "agent"))
        self.enterContext(patch.object(connection, "AGENT", self.base / "cli"))
        self.enterContext(patch.object(mesh, "kvm_state", return_value="inactive"))
        self.data = {"ip": "192.168.0.25", "edge": "right", "mode": "lan"}

    def test_drag_preserves_authorization(self):
        mesh.save_profile("lan", self.data["ip"], "right")
        config = mesh.mouse_config(self.data)
        config.write_text(config.read_text() + '\n[authorized_fingerprints]\n"abc" = "test"\n')
        for edge in ("left", "top", "bottom", "right"):
            self.assertEqual(mesh.dispatch("edge", edge), "refresh")
            parsed = tomllib.loads(mesh.mouse_config(mesh.profile()).read_text())
            self.assertEqual(parsed["clients"][0]["position"], edge)
            self.assertEqual(parsed["authorized_fingerprints"]["abc"], "test")

    def test_active_session_moves_without_stopping(self):
        mesh.save_profile("lan", self.data["ip"], "right")
        mesh.kvm_state.return_value = "active"
        before = "id 4: peer:4242 (right) active: true, ips: {192.168.0.25}"
        after = before.replace("(right)", "(left)")
        with patch.object(mesh, "run", side_effect=[before, "", after]) as run:
            self.assertEqual(mesh.dispatch("edge", "left"), "refresh")
        self.assertEqual(run.call_args_list[1].args, ("lan-mouse", "cli", "set-position", "4", "left"))
        self.assertEqual(mesh.profile()["edge"], "left")

    def test_missing_or_ambiguous_client_preserves_position(self):
        mesh.save_profile("lan", self.data["ip"], "right")
        mesh.kvm_state.return_value = "active"
        row = "id 0: peer:4242 (right) active: true, ips: {192.168.0.25}\n"
        for listing in [row * 2, row.replace(".25}", ".250}")]:
            with patch.object(mesh, "run", return_value=listing) as run:
                self.assertEqual(mesh.dispatch("edge", "left"), "edgeFailed")
                run.assert_called_once()
            self.assertEqual(mesh.profile()["edge"], "right")

    def test_rollback_on_write_failure(self):
        mesh.save_profile("lan", self.data["ip"], "right")
        mesh.kvm_state.return_value = "active"
        with patch.object(mesh, "live_client", return_value=("0", "right", True)), \
             patch.object(mesh, "set_live_edge") as move, \
             patch.object(connection, "write_atomic", side_effect=OSError()):
            self.assertEqual(mesh.dispatch("edge", "top"), "edgeFailed")
        self.assertEqual([call.args[-1] for call in move.call_args_list], ["top", "right"])
        self.assertEqual(mesh.profile()["edge"], "right")

    def test_personal_profile(self):
        connection.AGENT.touch()
        mouse = self.base / "lan-mouse/config.toml"
        connection.write_atomic(mouse, '[[clients]]\nposition = "right"\nips = ["192.168.0.25"]\n')
        config = connection.LEGACY / "config.json"
        connection.write_atomic(config, json.dumps({"devices": [
            {"role": "desktop", "ip": "192.168.0.2"}, {"role": "laptop", "ip": "192.168.0.25"}]}))
        self.assertTrue(mesh.active_profile()["legacy"])
        mesh.dispatch("edge", "top")
        self.assertEqual(json.loads(config.read_text())["devices"][0]["kvmEdge"], "top")
        self.assertEqual(connection.local_profile()["edge"], "top")

    def test_resume_with_disabled_sharing(self):
        with patch.object(connection, "latency", return_value=10), patch.object(connection, "run") as run:
            with patch.object(connection.time, "clock_gettime", side_effect=[100, 150, 155]), \
                 patch.object(connection.time, "monotonic", side_effect=[100, 110, 115]):
                for _ in range(3):
                    connection.monitor(self.data, mesh.UNIT, False, False, True)
            run.assert_called_once_with("kdeconnect-cli", "--refresh", timeout=6)

    def test_remote_returns_once(self):
        with patch.object(connection, "latency", side_effect=[3, None, None, 5, 6]), \
             patch.object(connection, "run") as run:
            for _ in range(5):
                connection.monitor(self.data, mesh.UNIT, True, False, True)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args_list[0].args, ("systemctl", "--user", "try-restart", mesh.UNIT))

    def test_recovery_retries(self):
        connection.write_atomic(self.base / "omarchy-mesh/watch.json",
                                json.dumps({"ip": self.data["ip"], "lost": 2}))
        with patch.object(connection, "latency", return_value=5), \
             patch.object(connection, "run", side_effect=[OSError(), ""]), \
             patch.object(connection.time, "clock_gettime", side_effect=[100, 101, 113]), \
             patch.object(connection.time, "monotonic", side_effect=[100, 101, 113]):
            results = [connection.monitor(self.data, mesh.UNIT, False, False, True) for _ in range(3)]
        self.assertEqual([result["retrying"] for result in results], [True, True, False])

    def test_rtt(self):
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "time=8.54 ms")):
            self.assertEqual(connection.latency(self.data["ip"]), 8.5)
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("ping", 2)):
            self.assertIsNone(connection.latency(self.data["ip"]))

    def test_clipboard_only_for_paired_devices(self):
        with patch.object(mesh, "devices", return_value={"paired": "Laptop"}), \
             patch.object(connection, "set_clipboard") as update:
            self.assertEqual(mesh.dispatch("autoOn", "absent"), "offline")
            update.assert_not_called()
            self.assertEqual(mesh.dispatch("autoOn", "paired"), "refresh")
            update.assert_called_once_with("paired", True)

    def test_clipboard_settings_roundtrip(self):
        original = connection.run
        def local(*args):
            if args[0] == "kwriteconfig6":
                return original(*args)
        with patch.object(connection, "run", side_effect=local):
            for value in (False, True, False):
                connection.set_clipboard("test_device", value)
                self.assertEqual(connection.clip_enabled("test_device"), value)
        self.assertIn("sendPassword=false", connection.clip_path("test_device").read_text())
