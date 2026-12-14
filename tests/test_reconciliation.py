import base64
import json
import os
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import connection
import mesh
import reconciliation as sync


class PairTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.keys = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(sync, "key_dir", return_value=self.keys))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.base)))
        self.enterContext(patch.object(connection, "BASE", self.base / "config"))
        self.enterContext(patch.object(sync, "WORK", self.base))
        self.enterContext(patch.object(sync, "SHARED", self.base / ".omarchy-mesh-sync"))
        (self.base / ".stfolder").mkdir()
        for config in (self.base / "0", self.base / "1", self.base / "config"):
            with patch.object(connection, "BASE", config):
                connection.write_atomic(sync.sync_flag(), "enabled")
        self.state = self.enterContext(patch.object(mesh, "kvm_state", return_value="inactive"))
        self.ips = ("192.168.0.5", "192.168.0.25")
        for i, edge in enumerate(("top", "right")):
            with patch.object(mesh, "CONFIG", self.base / str(i)):
                mesh.save_profile("lan", self.ips[1-i], edge)

    def node(self, i, edge=None, ui="1.5.7"):
        route = json.dumps([{"prefsrc": self.ips[i]}])
        with patch.dict(os.environ, MESH_UI_VERSION=ui), \
             patch.object(connection, "BASE", self.base / str(i)), \
             patch.object(mesh, "CONFIG", self.base / str(i)), \
             patch.object(connection, "run", return_value=route):
            if edge:
                self.assertEqual(mesh.dispatch("edge", edge), "refresh")
            return mesh.dispatch("reconcile")

    def test_peer_reports_loaded_panel_even_when_manifests_match(self):
        with patch.object(sync, "installed", return_value="1.5.7"):
            self.node(0, ui="1.5.7")
            pc = self.node(1, "right", ui="1.5.6")
            self.assertEqual(pc["peerVersion"], "1.5.7")
            self.assertFalse(pc["peerBehind"])
            laptop = self.node(0, ui="1.5.7")
            self.assertEqual(laptop["peerVersion"], "1.5.6")
            self.assertTrue(laptop["peerBehind"])
            self.assertEqual(laptop["layout"], "aligned")
            self.node(1, ui="1.5.7")
            laptop = self.node(0, ui="1.5.7")
            self.assertEqual(laptop["peerVersion"], "1.5.7")
            self.assertFalse(laptop["peerBehind"])
            self.assertEqual(laptop["layout"], "aligned")

    def test_missing_or_mismatched_ui_never_confirms_peer_version(self):
        first = self.node(0)
        self.assertFalse(first["peerVersionUnknown"])
        self.node(1)
        path = Path(first["peerPath"])
        legacy = sync.record(path)
        del legacy["uiVersion"]
        for record in (legacy, {**legacy, "uiVersion": "1.5.6"}):
            path.write_text(json.dumps(record))
            state = self.node(0, ui="1.5.8")
            self.assertEqual(state["peerVersion"], "")
            self.assertTrue(state["peerVersionUnknown"])
            self.assertFalse(state["peerBehind"])
            self.assertEqual(state["layout"], "aligned")

    def test_older_panel_uses_shell_ipc_when_available(self):
        with patch.dict(os.environ), patch.object(connection, "run", return_value="1.5.6\n") as run:
            os.environ.pop("MESH_UI_VERSION", None)
            self.assertEqual(sync.running_ui(), "1.5.6")
            run.assert_called_once_with("omarchy-shell", "bsantos.mesh", "uiVersion", timeout=2)
            run.return_value = "unavailable"
            self.assertEqual(sync.running_ui(), "")
            run.side_effect = subprocess.TimeoutExpired("omarchy-shell", 2)
            self.assertEqual(sync.running_ui(), "")

    def test_unavailable_ui_clears_previous_report_without_losing_layout(self):
        self.node(0, ui="1.5.6")
        self.node(1, ui="1.5.7")
        state = self.node(0, ui="")
        self.assertFalse(state["peerBehind"])
        peer = self.node(1)
        record = sync.record(Path(peer["peerPath"]))
        self.assertEqual(record["version"], sync.installed())
        self.assertEqual(record["uiVersion"], "")
        self.assertTrue(peer["peerVersionUnknown"])
        self.assertEqual(peer["layout"], "aligned")

    def test_ui_change_during_layout_failure_does_not_acknowledge_move(self):
        self.node(0)
        self.node(1, ui="1.5.6")
        self.node(0, "left")
        with patch.object(mesh, "ensure_monitor", return_value="edgeFailed"):
            self.assertEqual(self.node(1, ui="1.5.7")["layout"], "layoutError")
        state = self.node(0)
        self.assertEqual(state["peerVersion"], "1.5.7")
        self.assertEqual(state["layout"], "pending")

    def test_opt_in_required_even_when_both_folders_are_shared(self):
        old_work = self.base / "Work"
        (old_work / ".stfolder").mkdir(parents=True)
        with patch.object(connection, "BASE", self.base / "1"):
            sync.sync_flag().unlink()
        self.node(0, "top")
        result = self.node(1)
        self.assertEqual(result["layout"], "unlinked")
        self.assertFalse(result["syncEnabled"])
        self.assertNotIn("peerPath", result)
        self.assertFalse((old_work / ".omarchy-mesh-sync").exists())
        with patch.object(connection, "BASE", self.base / "1"), \
             patch.object(mesh, "CONFIG", self.base / "1"):
            self.assertEqual(mesh.active_profile()["edge"], "right")
            self.assertEqual(mesh.dispatch("enableSync"), "refresh")
        self.assertEqual(self.node(1)["edge"], "bottom")
        with patch.object(connection, "BASE", self.base / "1"), \
             patch.object(mesh, "CONFIG", self.base / "1"):
            self.assertEqual(mesh.dispatch("disableSync"), "refresh")
        self.assertEqual(self.node(1)["layout"], "unlinked")

    def test_first_migration_and_all_directions(self):
        self.assertEqual(self.node(1)["layout"], "pending")
        self.assertEqual(self.node(0)["layout"], "pending")
        self.assertEqual(self.node(1)["edge"], "bottom")
        self.assertEqual(self.node(0)["layout"], "aligned")
        for i in (0, 1):
            for edge, opposite in sync.OPPOSITE.items():
                self.assertEqual(self.node(i, edge)["layout"], "pending")
                self.assertEqual(self.node(1-i)["edge"], opposite)
                self.assertEqual(self.node(i)["layout"], "aligned")

    def test_offline_edits_and_recovery(self):
        self.node(0, "bottom")
        self.node(0, "left")
        with patch.object(mesh, "ensure_monitor", return_value="edgeFailed"):
            self.assertEqual(self.node(1)["layout"], "layoutError")
        self.assertEqual(self.node(0)["layout"], "pending")
        self.assertEqual(self.node(1)["edge"], "right")
        self.assertEqual(self.node(0)["layout"], "aligned")

    def test_simultaneous_offline_changes(self):
        self.node(0, "left")
        first = next(sync.SHARED.glob("*/a.json"))
        saved = first.read_bytes()
        first.unlink()
        self.node(1, "top")
        first.write_bytes(saved)
        self.assertEqual(self.node(0)["edge"], "bottom")
        self.assertEqual(self.node(1)["layout"], "aligned")

    def test_stale_daemon(self):
        self.state.return_value = "active"
        with patch.object(mesh, "live_client", return_value=("9", "left", True)), \
             patch.object(mesh, "set_live_edge") as change:
            self.node(0)
            self.assertEqual(change.call_args.args[-1], "top")

    def test_only_changed_file_scanned(self):
        config = self.base / "syncthing/config.xml"
        config.parent.mkdir()
        config.write_text(f"""<configuration>
          <folder id="test-folder" type="sendreceive" path="{self.base}"/>
          <gui><apikey>test</apikey><address>127.0.0.1:8384</address></gui>
        </configuration>""")
        with patch.object(sync.http.client, "HTTPConnection") as http:
            http.return_value.getresponse.return_value.status = 200
            self.node(0)
            self.node(0)
            self.assertEqual(http.call_count, 1)
            verb, url = http.return_value.request.call_args.args
            self.assertEqual(verb, "POST")
            self.assertEqual(urlsplit(url).path, "/rest/db/scan")
            params = parse_qs(urlsplit(url).query)
            self.assertEqual(params["folder"], ["test-folder"])
            file = next(sync.SHARED.glob("*/a.json"))
            self.assertEqual(params["sub"], [str(file.relative_to(self.base))])
            self.node(0, "bottom")
            self.assertEqual(http.call_count, 2)
            config.write_text(config.read_text().replace('id="test-folder"', 'id=""'))
            self.node(0, "top")
            self.assertEqual(http.call_count, 2)
            self.assertEqual(sync.record(file)["edge"], "top")

    def test_scan_failure_preserves_layout_and_paths(self):
        with patch.object(sync, "scan_file", return_value=False):
            local = self.node(0, "right")
            peer = self.node(1)
            self.assertEqual(peer["edge"], "left")
            self.assertEqual(Path(local["peerPath"]).name, "b.json")
            self.assertEqual(self.node(0)["layout"], "aligned")

    def test_guided_setup_creates_and_accepts_only_mesh_share(self):
        offer_id = "omarchy-mesh-" + "3" * 16
        own = "-".join(["AAAAAAA"] * 8)
        peer = "-".join(["BBBBBBB"] * 8)
        config = object()
        valid = {"label": "MeshSync", "receiveEncrypted": False, "remoteEncrypted": False}
        offers = {
            offer_id: {"offeredBy": {peer: valid}},
            "unrelated-folder": {"offeredBy": {peer: valid}},
            "omarchy-mesh-" + "4" * 16: {"offeredBy": {peer: {**valid, "receiveEncrypted": True}}},
        }
        dedicated = self.base / "fresh-MeshSync"
        with patch.object(sync, "WORK", dedicated), \
             patch.object(sync, "SHARED", dedicated / ".omarchy-mesh-sync"), \
             patch.object(sync, "syncthing_request", return_value=offers) as api:
            self.assertEqual(sync.pending_folders(config, {peer: "Notebook"}),
                             {offer_id + ":" + peer: (offer_id, peer)})
            api.return_value = [{"id": "work", "path": str(self.base / "Work")}]
            self.assertTrue(sync.share_folder(config, own, peer, offer_id))
            posted = api.call_args.args[-1]
            self.assertEqual(posted["id"], offer_id)
            self.assertEqual(posted["path"], str(dedicated))
            self.assertEqual(posted["devices"], [{"deviceID": own}, {"deviceID": peer}])
            self.assertEqual(posted["type"], "sendreceive")
            api.reset_mock()
            api.return_value = [{"id": "work", "path": str(dedicated)}]
            self.assertFalse(sync.share_folder(config, own, peer))
            self.assertEqual(api.call_count, 1)
            api.return_value = []
            dedicated.mkdir()
            (dedicated / "private.txt").write_text("do not share")
            with self.assertRaises(ValueError):
                sync.share_folder(config, own, peer)

    def test_loaded_ui_version_matches_manifest(self):
        panel = (sync.ROOT / "Panel.qml").read_text()
        self.assertIn(f'readonly property string pluginVersion: "{sync.installed()}"', panel)
        self.assertIn("function uiVersion(): string { return root.pluginVersion }", panel)

    def test_tampered_signature_and_metadata(self):
        sync.publish_local()
        path = sync.SHARED / "release.json"
        release = sync.read(path)
        self.assertTrue(sync.verified(release))
        pin = sync.fingerprint(release["signer"])
        self.assertEqual(sync.trust(pin), "refresh")
        self.assertTrue(sync.trusted(release))
        for key, value in [("version", "9.9.9"), ("files", {}), ("signature", ""), ("signer", None)]:
            altered = {**release, key: value}
            self.assertFalse(sync.trusted(altered))
        self.assertFalse(sync.verified({"version": "9.9.9", "files": {}}))
        self.assertFalse(any(f.name == "device" for f in sync.SHARED.rglob("*")))

    def test_reject_classical_public_key(self):
        key = self.keys / "classical.pem"
        subprocess.run(["openssl", "genpkey", "-algorithm", "ED25519", "-out", key], check=True)
        der = subprocess.check_output(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"])
        self.assertEqual(sync.fingerprint(base64.b64encode(der).decode("ascii")), "")
        sync.publish_local()
        release = sync.read(sync.SHARED / "release.json")
        self.assertTrue(sync.fingerprint(release["signer"]).startswith("SHA384:"))
        self.assertEqual((self.keys / "device-ml-dsa-65.pem").stat().st_mode & 0o777, 0o600)

    def test_trust_not_transferred_to_another_key(self):
        sync.publish_local()
        original = sync.read(sync.SHARED / "release.json")
        sync.trust(sync.fingerprint(original["signer"]))
        with patch.object(sync, "key_dir", return_value=self.keys/"other"), \
             patch.object(sync, "installed", return_value="9.9.9"):
            sync.publish_local()
        other = sync.read(sync.SHARED / "release.json")
        self.assertTrue(sync.verified(other))
        self.assertFalse(sync.trusted(other))

    def test_update_staged_and_verified(self):
        source = self.base / "omarchy-mesh-public"
        dest = self.base / "omarchy/plugins/bsantos.mesh"
        for name in sync.FILES:
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(sync.ROOT / name, source / name)
        shutil.copytree(source, dest)
        (dest / "manifest.json").write_text('{"version":"1.2.3"}')
        with patch.object(sync, "ROOT", source):
            sync.publish_local()
        connection.write_atomic(self.base / "omarchy-mesh-public/sync-enabled", "enabled")
        with patch.object(sync, "ROOT", dest), patch.object(connection, "BASE", self.base):
            self.assertEqual(sync.available(), "")
            pin = sync.update_info()["signer"]
            self.assertEqual(sync.trust("wrong"), "invalidSignature")
            self.assertEqual(sync.trust(pin), "refresh")
            wanted = sync.available()
            self.assertTrue(wanted)
            (source / "Panel.qml").write_text("incomplete")
            self.assertEqual(sync.upgrade(wanted), "waitingFiles")
            shutil.copyfile(dest / "Panel.qml", source / "Panel.qml")
            run = connection.run

            def simulate(*args, **kwargs):
                if args[0] == "mv":
                    return run(*args)
                if args[0] == "omarchy-shell" and fail:
                    raise OSError()

            with patch.object(connection, "run", side_effect=simulate):
                fail = True
                with self.assertRaises(OSError):
                    sync.upgrade(wanted)
                self.assertEqual(sync.installed(), "1.2.3")
                fail = False
                self.assertEqual(sync.upgrade(wanted), "refresh")
                self.assertEqual(sync.installed(), wanted)
                self.assertEqual(sync.available(), "")
                self.assertEqual(len(list(dest.parents[1].glob(".mesh-install.*"))), 1)
