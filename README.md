# <img src="icon.png" width="36" height="36" alt=""> Omarchy Mesh

Share a mouse, keyboard and clipboard between two computers. Move the pointer from your desktop to your laptop, paste what you just copied or send a file or link from the Omarchy bar.

[Watch the 24-second demo](https://github.com/Brunovski3/omarchy-mesh/raw/refs/heads/main/docs/mesh-demo.mp4) · [Omarchy Marketplace](https://plugins.omarchy.org/plugin.html?id=bsantos.mesh) · [Português do Brasil](LEIA-ME.md)

[![Omarchy Mesh demo with sample devices. A desktop and laptop share a mouse, keyboard and clipboard.](docs/intro.gif)](https://github.com/Brunovski3/omarchy-mesh/raw/refs/heads/main/docs/mesh-demo.mp4)

## Connect two computers

Run this in a graphical Omarchy session **on both computers**.

```sh
omarchy plugin add https://github.com/Brunovski3/omarchy-mesh --enable
```

1. Place the widget on both bars. Choose a network and click **Install and connect** on each PC to start setup. If packages are missing, Omarchy opens a terminal for approval. No commands are required.
2. If several PCs appear, select the other address. Compare the entire code on both screens. Click **Pair** on both computers only if the codes match. This grants the other PC control of your keyboard and mouse.
3. Mesh saves both authorizations, chooses opposite edges and starts sharing. Adjust placement under **Screens**. With reconnect enabled, Mesh resumes sharing when the widget starts unless you stopped sharing.

Discovery lasts up to 90 seconds. Open setup on both PCs to retry. For different networks, cancel local discovery, select **Tailscale** and sign in to the same tailnet. Existing profiles are preserved. To pair again, pause sharing and use **Screens → Run setup again → Pair** on both PCs.

Pairing uses UDP and TCP port 42429. Broadcast discovery requires a shared private IPv4 subnet. Lan Mouse uses UDP 4242. Mesh keeps the private key under `omarchy-mesh-public/mesh.pem` in your config directory. Pair again after an address or identity change.

Move the pointer across the edge and type in an editor on the other computer. Move back through the opposite edge to return.

![Setup, Overview and Screens tabs with sample devices](docs/screenshots.png)

## What you can do from the bar

- **Arrange screens.** Drag a screen in **Screens** or use the arrows. If Lan Mouse cannot identify the running client, pause sharing before moving it.
- **Send files, links or text.** Pair devices in KDE Connect, select a recipient in **Overview** and choose a quick action. If discovery fails, try **Add this IP to KDE Connect**.
- **Sync copied text.** Enable the clipboard plugin in KDE Connect on both devices, then turn on **Text sync**. Mesh excludes content marked as a password, but some apps leave secrets unmarked.
- **Check the connection.** Open or refresh the panel to see latency. With reconnect enabled, Mesh checks the connection when the computer wakes up.

## Updates and dependencies

Run `omarchy plugin update bsantos.mesh` to review changes in a terminal and confirm installation. Starting with 1.5.8, Mesh only checks GitHub if you opt in. Enable checks with `omarchy bar set bsantos.mesh checkForUpdates true --json`. To turn them off, replace `true` with `false`.

Mesh compares your Git commit with the official repository’s HEAD at most once every six hours. It skips local edits, forks and active input sharing. If the commits differ, **Review update** opens the same interactive Omarchy command. You can cancel after reading the changes.

<details>
<summary>Packages, manual installation and the optional Mesh agent</summary>

Omarchy installs missing packages with your approval. The installer checks for Python, jq, Lan Mouse, KDE Connect, KConfig, Zenity, wl-clipboard, iputils, iproute2, procps-ng, inotify-tools, D-Bus, OpenSSL 3.5 or later and Syncthing. Tailscale is installed only when selected. Screen synchronization is optional and starts disabled.

**Upgrading from a pre-1.6 archive:** install the 1.6 archive on each PC once. Earlier offline updaters do not include the new pairing module in their file list. Git installations use the regular Omarchy update command.

If you downloaded an archive, extract it and run `bash install.sh` as your regular user. The installer preserves existing profiles by default. You can also run `bash install.sh --lan`, `bash install.sh --tailscale` or `bash install.sh --keep`. Stop input sharing before switching networks. The installer may restart the Omarchy shell if it still displays an older widget. Git checkouts and symbolic links stay in place.

The separate Mesh agent adds Android screenshots, remote clipboard retrieval and a mobile companion. It manages its own sharing state. Choose one clipboard sync provider per pair.

</details>

## Optional screen synchronization

1. Open **Screens → Mesh sync** on both computers. If this is the first pairing, use **Copy my ID**, then use **Add the other PC** to enter that ID on the opposite machine. On the first machine, use **Add the other PC** and confirm the detected pairing request. If Syncthing has not detected the request, enter the second PC’s ID manually.
2. On one computer, choose **Send invitation** and select the other PC.
3. On the receiving computer, choose **Accept invitation** and select the sender. If the list is empty, wait a few seconds and check again.

Mesh creates the dedicated `~/MeshSync` folder on both computers and enables syncing. This flow uses the Syncthing HTTP API on loopback and starts the Syncthing user service as needed. You can also share the dedicated folder manually in Syncthing and enable it in Mesh. Without sync, choose opposite screen edges manually.

Enable sync separately on each device, including computers that previously shared layouts through `~/Work`. Only share `~/MeshSync` with devices you trust to change screen positions. Existing records in Work can be left in place.

**Disable in Mesh only** stops applying incoming screen positions and checking for signed packages in that folder. Optional GitHub checks have a separate setting. The Syncthing share stays configured and can still transfer files placed in `~/MeshSync`. To stop transfers, select **Manage folder in Syncthing** in the Mesh panel. In Syncthing, find **MeshSync** and choose **Pause**, or choose **Edit → Remove** to unshare the folder on that computer. Repeat on the other computer if you want its share paused or removed too. Check the folder status in Syncthing before placing any files there.

Place the notebook above the desktop. The desktop uses the top edge and the notebook uses the bottom edge. **Screens aligned** means both computers recorded opposite edges for the same revision. This status can remain visible while a computer sleeps. A new edit waits for the other computer to confirm it.

**Other PC** shows the last widget version reported through Syncthing. It can be out of date while the other computer is offline. If you see **version unknown**, update Mesh to 1.5.8 or later on both computers and let them sync. To check a computer directly, run `omarchy-shell bsantos.mesh uiVersion` on it.

Each side writes its version, edge, revision and origin to its own file under `.omarchy-mesh-sync`. The pair directory derives from the two IPv4 addresses. Higher revisions win. Ties prefer vertical layouts, then a stable device order. The layout files contain no clipboard data.

A local inotify watcher picks up incoming files. On a change, Mesh requests a scan of only the changed Mesh file through Syncthing’s local HTTP interface on 127.0.0.1. It reads the API key from the local Syncthing configuration for that request. Other configurations fall back to normal Syncthing delays. Mesh leaves project scan schedules alone.

## Signed local updates

If migrating from an Ed25519 version, install 1.5.0 or later manually on both computers to switch to ML-DSA-65. Compare and confirm the new SHA-384 fingerprint. A previously trusted Ed25519 key does not carry over. Only install initial packages from a source you trust. Installations from a release archive use these signed updates.

For a local update, place the new source in `~/MeshSync/omarchy-mesh-public`. Install it on the first PC. The installer signs the version and SHA-384 hashes of the runtime files with a dedicated ML-DSA-65 key. It saves the private key in the local Mesh configuration under `signing/device-ml-dsa-65.pem`. Keep that directory private. If you connected Syncthing after installation, announce the current version with the following command.

```sh
python3 -B ~/.config/omarchy/plugins/bsantos.mesh/mesh.py announce
```

When a newer version arrives, compare **Verify other PC’s key** with **Screens → This PC’s key** on the sending machine. Check the entire fingerprint directly. Cancel if it differs. Accepting a key replaces the previous trusted signer. A signature authenticates the sending device. Review the source before installing or signing a release.

The install button appears after local trust, signature and file checks. Mesh verifies the staged copy again, validates the plugin, swaps directories and keeps the old copy under `~/.config/omarchy/.mesh-install.*`. Check the loaded version with `omarchy-shell bsantos.mesh uiVersion`. If the interface is stale, run `omarchy restart shell`.

## Transport security

ML-DSA-65 authenticates Mesh update packages. Layout records are still unsigned. The plugin relies on Lan Mouse for input, KDE Connect for clipboard and file transfers, and Syncthing for shared folders. Those apps control their own transport and routing. See the [Tailscale post-quantum documentation](https://tailscale.com/docs/concepts/post-quantum-cryptography) for traffic carried by Tailscale.

## Connection and removal

Opening or refreshing the panel measures latency with ICMP. Firewalls can block ping while sharing works. With reconnect enabled, a local logind wake event triggers a check after resume. Mesh uses events for layout and version changes. The connected apps and the optional agent manage their own traffic.

Turn off input and clipboard sharing before removing the widget. Remove manually added addresses and pairing permissions in the corresponding apps as needed.

```sh
omarchy plugin remove bsantos.mesh
```

This leaves applications, services, keys and profiles in place. Local settings are under `~/.config/omarchy-mesh-public` or the equivalent XDG configuration directory.

## Development checks

Keep the version in manifest.json and Panel.qml in sync. Run these checks in an Omarchy development environment.

```sh
omarchy plugin validate .
bash -n install.sh
python3 -B -m unittest discover -s tests
```

Installer tests use temporary homes and simulated package, login and desktop commands. Verify real keyboard transfer, suspension and reconnection on two graphical sessions before distributing a release.
