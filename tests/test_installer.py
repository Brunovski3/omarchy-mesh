"""Run the actual installer in a private home with fake desktop and package tools."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class InstallerTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.dest = self.home / ".config/omarchy/plugins/bsantos.mesh"
        self.log = self.home / "calls"
        self.env = dict(HOME=str(self.home), PATH=str(self.home)+":/usr/bin",
                        LANG="en_US.UTF-8", LOG=str(self.log),
                        VERSION=json.loads((ROOT / "manifest.json").read_text())["version"])
        for name, body in {
            "omarchy-shell": 'if [[ $2 == uiVersion ]]; then echo "$VERSION"; fi',
            "omarchy": 'if [[ $2 == validate ]]; then exec /usr/bin/omarchy-plugin-validate "$3"; fi',
            "pacman": "exit 1",
            "sudo": "exit 0",
            "systemctl": 'if [[ $1 == is-active ]]; then exit 1; fi; echo inactive',
            "pgrep": "exit 1",
            "gum": 'if [[ $CANCEL == yes ]]; then exit 130; fi; echo "$3"',
            "zenity": '''if [[ $* == *--entry* ]]; then echo 192.168.0.25
                         elif [[ $* == *--column=IP* ]]; then echo 100.64.1.9
                         else echo top; fi''',
            "tailscale": '''if grep -q 'sudo tailscale up' "$LOG"; then
              echo '{"BackendState":"Running","Peer":{"a":{"Online":true,"HostName":"PC","TailscaleIPs":["100.64.1.9"]}}}'
              else echo '{"BackendState":"NeedsLogin"}'; fi''',
        }.items():
            tool = self.home / name
            tool.write_text('#!/bin/bash\necho "'+name+' $*" >> "$LOG"\n'+body+'\n')
            tool.chmod(0o755)

    def test_welcome_opens_setup_without_installing(self):
        result = self.install("--startup")
        self.assertTrue(json.loads(result.stdout)["welcome"])
        calls = self.log.read_text() if self.log.exists() else ""
        self.assertNotIn("omarchy pkg", calls)
        self.assertNotIn("sudo ", calls)
        panel = (ROOT / "Panel.qml").read_text()
        welcome = panel.split("if (result.welcome", 1)[1].split("if (result.resume", 1)[0]
        self.assertIn("Qt.callLater(root.open)", welcome)
        self.assertNotIn("prepare", welcome)

    def install(self, *options, check=True):
        return subprocess.run(["bash", "install.sh", *options], env=self.env, cwd=ROOT,
                              capture_output=True, text=True, timeout=20, check=check)

    def profile(self):
        return json.loads((self.home / ".config/omarchy-mesh-public/network.json").read_text())

    def test_auto_installs_missing_packages_before_enrollment(self):
        for name, body in {
            "omarchy-launch-terminal": 'shift; exec "$@"',
            "python3": 'echo \'"refresh"\'',
        }.items():
            command = self.home / name
            command.write_text('#!/bin/bash\necho "' + name + ' $*" >> "$LOG"\n' + body + '\n')
            command.chmod(0o755)
        self.install("--auto", "lan")
        calls = self.log.read_text()
        self.assertEqual(calls.count("omarchy pkg add"), 1)
        self.assertLess(calls.index("omarchy pkg add"), calls.index("mesh.py enroll lan"))
        self.assertNotIn("tailscale", calls)
        self.assertFalse(self.dest.exists())

    def test_fresh_local_then_reinstall(self):
        self.install()
        self.assertEqual(self.profile(), {"mode":"lan", "ip":"192.168.0.25", "edge":"top"})
        self.assertTrue((self.dest/"install.sh").exists())
        self.assertIn("lan-mouse kdeconnect", self.log.read_text())
        self.assertNotIn("tailscale", self.log.read_text())
        self.assertNotIn("sudo ", self.log.read_text())
        self.install()
        self.assertEqual(self.log.read_text().count("gum choose"), 1)
        self.assertEqual(self.profile()["mode"], "lan")

    def test_fresh_tailscale(self):
        self.install("--tailscale")
        self.assertEqual(self.profile()["ip"], "100.64.1.9")
        self.assertIn("sudo systemctl enable --now tailscaled.service", self.log.read_text())
        self.assertIn("sudo tailscale up", self.log.read_text())

    def test_cancel_before_packages(self):
        self.env["CANCEL"] = "yes"
        self.assertEqual(self.install(check=False).returncode, 130)
        self.assertNotIn("pkg add", self.log.read_text())
        self.assertFalse(self.dest.exists())

    def test_catalog_setup_preserves_checkout(self):
        self.install("--keep")
        (self.dest/".git").mkdir()
        self.install("--prepare", "lan")
        self.assertTrue((self.dest/".git").is_dir())
        self.assertEqual(self.profile()["mode"], "lan")

    def test_catalog_setup_with_custom_xdg_config(self):
        self.env["XDG_CONFIG_HOME"] = str(self.home / "custom-config")
        self.install("--prepare", "lan")
        profile = Path(self.env["XDG_CONFIG_HOME"]) / "omarchy-mesh-public/network.json"
        self.assertEqual(json.loads(profile.read_text())["mode"], "lan")
        self.assertFalse(self.dest.exists())
