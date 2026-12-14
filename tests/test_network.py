import json
import subprocess
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

import mesh


class NetworkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.enterContext(patch.object(mesh, "CONFIG", Path(folder.name)))
        self.enterContext(patch.object(mesh, "kvm_state", return_value="inactive"))
        self.local = self.enterContext(patch.object(mesh, "local_addresses", return_value=[]))
        self.run_tool = self.enterContext(patch.object(mesh, "run"))

    def test_welcome_only_opens_once_on_explicit_startup_check(self):
        with patch.object(mesh, "active_profile", return_value={}), \
             patch.object(mesh.connection, "agent_installed", return_value=False):
            self.assertNotIn("welcome", mesh.dispatch("status"))
            self.assertTrue(mesh.dispatch("status", "welcome")["welcome"])
            self.assertNotIn("welcome", mesh.dispatch("status", "welcome"))

    def test_welcome_skips_configured_profiles_and_legacy_agent(self):
        for profile, agent in (({"ip": "192.168.1.25"}, False), ({}, True)):
            with self.subTest(profile=profile, agent=agent), \
                 patch.object(mesh, "active_profile", return_value=profile), \
                 patch.object(mesh.connection, "agent_installed", return_value=agent):
                self.assertNotIn("welcome", mesh.dispatch("status", "welcome"))
                self.assertFalse((mesh.CONFIG / "welcome-shown").exists())

    def test_catalog_update_uses_omarchy_and_throttles_restarts(self):
        self.run_tool.side_effect = [mesh.CATALOG_ORIGIN + ".git\n", "", ""]
        with patch.object(mesh, "catalog_checkout", return_value=True):
            self.assertEqual(mesh.dispatch("catalogUpdate"), "ok")
            self.run_tool.assert_called_with(
                "timeout", "--kill-after=5s", "120s", "omarchy", "plugin", "update",
                "bsantos.mesh", "--yes", timeout=None,
            )
            self.assertEqual(mesh.dispatch("catalogUpdate"), "skipped")
            self.assertEqual(self.run_tool.call_count, 3)

    def test_catalog_update_skips_local_installs(self):
        with patch.object(mesh, "catalog_checkout", return_value=False):
            self.assertEqual(mesh.dispatch("catalogUpdate"), "skipped")
        self.run_tool.assert_not_called()

    def test_catalog_update_skips_forks_dirty_checkouts_and_active_input_sharing(self):
        for origin, git_status, kvm in (
            ("https://github.com/example/omarchy-mesh", "", "inactive"),
            (mesh.CATALOG_ORIGIN, " M Panel.qml", "inactive"),
            (mesh.CATALOG_ORIGIN, "", "active"),
        ):
            with self.subTest(origin=origin, git_status=git_status, kvm=kvm), \
                 patch.object(mesh, "catalog_checkout", return_value=True), \
                 patch.object(mesh, "kvm_state", return_value=kvm):
                self.run_tool.reset_mock()
                self.run_tool.side_effect = [origin, git_status]
                self.assertEqual(mesh.dispatch("catalogUpdate"), "skipped")
                self.assertLessEqual(self.run_tool.call_count, 2)
                self.assertFalse((mesh.CONFIG / "catalog-update").read_text())

    def test_guide_is_per_peer(self):
        with patch.object(mesh.connection, "agent_installed", return_value=False), \
             patch.object(mesh.shutil, "which", return_value=None):
            self.assertTrue(mesh.status()["setup"])
            mesh.save_profile("lan", "192.168.1.25", "top")
            self.assertEqual(mesh.dispatch("finishSetup"), "refresh")
            self.assertFalse(mesh.status()["setup"])
            mesh.save_profile("lan", "192.168.1.26", "top")
            self.assertTrue(mesh.status()["setup"])
            mesh.save_profile("lan", "192.168.1.25", "left")
            mesh.dispatch("restartSetup")
            self.assertTrue(mesh.status()["setup"])

    def test_lan_without_tailscale(self):
        self.run_tool.side_effect = ["192.168.0.25", "left"]
        self.assertEqual(mesh.dispatch("lan"), "refresh")
        config = tomllib.loads(mesh.mouse_config(mesh.profile()).read_text())
        self.assertEqual(config["clients"][0]["position"], "left")
        self.assertEqual(config["clients"][0]["ips"], ["192.168.0.25"])
        self.assertTrue(all(call.args[0] == "zenity" for call in self.run_tool.call_args_list))

    def test_tailnet_filters_offline_and_invalid(self):
        peers = {"a": {"Online": True, "TailscaleIPs": ["100.64.2.1", "fd00::1"]},
                 "b": {"Online": False, "TailscaleIPs": ["100.64.2.2"]}}
        self.run_tool.side_effect = [json.dumps({"BackendState": "Running", "Peer": peers}),
                                     "100.64.2.1", "right"]
        self.assertEqual(mesh.dispatch("tailscale"), "refresh")
        self.assertNotIn("100.64.2.2", self.run_tool.call_args_list[1].args)
        self.assertEqual(mesh.profile()["mode"], "tailscale")

    def test_cancel_keeps_previous_selection(self):
        mesh.save_profile("lan", "10.0.0.2", "left")
        self.run_tool.side_effect = ["10.0.0.3", subprocess.CalledProcessError(1, "zenity")]
        self.assertEqual(mesh.dispatch("lan"), "cancel")
        self.assertEqual(mesh.profile()["ip"], "10.0.0.2")

    def test_reuse_and_isolate_configs(self):
        mesh.save_profile("lan", "10.0.0.2", "left")
        original = mesh.mouse_config(mesh.profile())
        original.write_text("# saved settings")
        mesh.save_profile("tailscale", "100.64.2.1", "left")
        self.assertNotEqual(original, mesh.mouse_config(mesh.profile()))
        mesh.save_profile("lan", "10.0.0.2", "left")
        self.assertEqual(original.read_text(), "# saved settings")

    def test_reject_self_address(self):
        self.local.return_value = ["192.168.0.5"]
        self.run_tool.return_value = "192.168.0.5"
        self.assertEqual(mesh.dispatch("lan"), "invalidIp")
        self.assertIn("192.168.0.5", self.run_tool.call_args.args[-1])
        self.assertFalse(mesh.profile())

    def test_accent_saved_and_reset_locally(self):
        self.assertEqual(mesh.dispatch("accent", "#BB9AF7"), {"accent": "#bb9af7"})
        self.assertEqual(mesh.dispatch("accent", "bad"), "failed")
        self.assertEqual(mesh.accent(), "#bb9af7")
        self.run_tool.assert_not_called()
        self.run_tool.return_value = "rgb(112,214,196)"
        self.assertEqual(mesh.dispatch("accent", "custom"), {"accent": "#70d6c4"})
        self.assertEqual(mesh.dispatch("accent", "theme"), {"accent": ""})
        self.assertFalse((mesh.CONFIG / "accent").exists())

    def test_syncthing_setup_opens_ui_only_on_demand(self):
        with patch.object(mesh, "active_profile", return_value={}):
            self.assertEqual(mesh.dispatch("syncSetup"), "syncHelp")
        self.assertEqual([item.args for item in self.run_tool.call_args_list], [
            ("systemctl", "--user", "start", "syncthing.service"), ("syncthing", "browser")])

    def test_mesh_pairs_new_syncthing_peer_without_replacing_an_existing_one(self):
        own = "-".join(["AAAAAAA"] * 8)
        peer = "-".join(["BBBBBBB"] * 8)
        self.run_tool.return_value = peer
        sync = mesh.reconciliation
        with patch.object(sync, "syncthing_config"), patch.object(sync, "locked"), \
             patch.object(sync, "syncthing_peers", return_value=(own, {})), \
             patch.object(sync, "syncthing_request", return_value=[]) as api:
            self.assertEqual(mesh.dispatch("pairSyncPeer"), "syncPeerAdded")
            self.assertEqual(api.call_args.args[1:],
                             ("POST", "/rest/config/devices", {"deviceID": peer, "addresses": ["dynamic"]}))
            api.reset_mock()
            api.side_effect = [{}, [{"deviceID": peer}], {}]
            self.assertEqual(mesh.dispatch("pairSyncPeer"), "syncPeerAdded")
            self.assertEqual(api.call_count, 2)
            self.run_tool.return_value = own
            self.assertEqual(mesh.dispatch("pairSyncPeer"), "invalidSyncId")

    def test_pairing_suggests_a_pending_device(self):
        own = "-".join(["AAAAAAA"] * 8)
        peer = "-".join(["BBBBBBB"] * 8)
        self.run_tool.return_value = peer
        sync = mesh.reconciliation
        with patch.object(sync, "syncthing_config"), patch.object(sync, "locked"), \
             patch.object(sync, "syncthing_peers", return_value=(own, {})), \
             patch.object(sync, "syncthing_request", side_effect=[{peer: {"name": "Notebook"}}, [], None]) as api:
            self.assertEqual(mesh.dispatch("pairSyncPeer"), "syncPeerAdded")
            self.assertIn("--list", self.run_tool.call_args.args)
            self.assertEqual(api.call_args.args[-1]["deviceID"], peer)

    def test_accept_without_invite_never_creates_share(self):
        sync = mesh.reconciliation
        profile = {"ip": "192.168.1.25", "mode": "lan", "edge": "right"}
        with patch.object(mesh, "active_profile", return_value=profile), \
             patch.object(sync, "syncthing_config"), \
             patch.object(sync, "syncthing_peers", return_value=("own", {"peer": "Notebook"})), \
             patch.object(sync, "pending_folders", return_value={}), \
             patch.object(sync, "share_folder") as share:
            self.assertEqual(mesh.dispatch("acceptSync"), "syncNoInvite")
            share.assert_not_called()

    def test_manage_sync_opens_browser_without_starting_service(self):
        with patch.object(mesh, "active_profile", return_value={}):
            self.assertEqual(mesh.dispatch("openSyncManager"), "cancel")
        self.run_tool.assert_called_once_with("syncthing", "browser")

    def test_invalid_input(self):
        for address in ("127.0.0.1", "8.8.8.8", "100.64.2.1", "10.0.0.1\n[other]"):
            self.assertFalse(mesh.valid_ip("lan", address))
        self.assertFalse(mesh.valid_ip("tailscale", "10.0.0.1"))

    def test_kde_keeps_other_addresses(self):
        self.run_tool.return_value = '{"type":"as","data":["10.1.2.3"]}'
        mesh.add_kde_address("100.64.2.1")
        self.assertEqual(self.run_tool.call_args_list[1].args[-3:], ("2", "10.1.2.3", "100.64.2.1"))

    def test_external_kvm_and_offline_target(self):
        mesh.save_profile("lan", "10.1.2.3", "right")
        mesh.kvm_state.return_value = "external"
        self.assertEqual(mesh.dispatch("configure"), "externalActive")
        self.assertEqual(mesh.dispatch("start"), "refresh")
        self.run_tool.assert_not_called()
        self.run_tool.return_value = ""
        self.assertEqual(mesh.dispatch("clipboard", "gone"), "offline")

    def test_name_is_plain_text(self):
        self.run_tool.return_value = 'dev_1 <img src="https://example.invalid/image">\n'
        self.assertTrue(mesh.devices()["dev_1"].startswith("<img"))
        panel = (Path(mesh.__file__).parent / "MeshPanel.qml").read_text()
        self.assertIn("textFormat: Text.PlainText", panel)
