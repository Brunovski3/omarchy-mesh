# <img src="icon.png" width="32" height="32" alt=""> Omarchy Mesh 1.5.7

Share a mouse and keyboard across two computers. Send files, text and links to paired KDE Connect devices. The bar widget includes setup, screen positioning and a local color picker. English and Brazilian Portuguese are included.

![First-run setup, device overview and screen placement with sample devices](preview.png)

## Install on both computers

In your Omarchy session, run:

```sh
omarchy plugin add https://github.com/Brunovski3/omarchy-mesh --enable
```

Mesh opens its setup guide the first time it is enabled on an unconfigured computer. Choose a network and select **Install and connect** to install missing dependencies and pick the other computer. To resume later, click the Mesh icon in the bar.

Starting with 1.5.7, enabled catalog installations check the official GitHub repository every six hours and apply updates with Omarchy. Mesh waits for the panel to close and input sharing to stop. Automatic updates skip checkouts with local changes. To turn them off, run `omarchy bar set bsantos.mesh autoUpdate false --json`. Use `omarchy plugin update bsantos.mesh` to update immediately or to bring a pre-1.5.7 Git installation onto this version.

If you downloaded a release archive, extract it and run `bash install.sh` as your regular user. This installer leaves Git checkouts and symbolic links in place.

Choose the same connection type on both computers.

| Choice | When to use it | What happens |
| --- | --- | --- |
| Local network | Both computers are on the same home or office network | Enter the private IPv4 address shown on the other computer. No account needed. |
| Tailscale | Computers on different networks, or an existing tailnet | Mesh installs Tailscale if missing, starts its service if needed and asks you to sign in if disconnected. Pick the other online computer. |

The installer preserves existing profiles by default. You can also run `bash install.sh --lan`, `bash install.sh --tailscale` or `bash install.sh --keep`. Stop input sharing before switching networks. The installer may restart the Omarchy shell if it still displays an older widget.

Omarchy installs missing packages with your system authorization. The base list includes Python, jq, Lan Mouse, KDE Connect, KConfig, Zenity, wl-clipboard, iputils, iproute2, procps-ng, inotify-tools, D-Bus, OpenSSL 3.5 or later and Syncthing. Only the Tailscale option requests Tailscale. Syncthing is optional for using the keyboard and mouse. Choosing a network does not create a Syncthing share.

## First connection

1. Select the edge of this computer that leads to the other screen.
2. Open Lan Mouse on both computers. Compare fingerprints directly and approve each device. Save and close the standalone apps before enabling the header switch. The setup guide can be reopened under **Screens**.
3. For file and clipboard sharing, pair both ends in KDE Connect. Use **Add this IP to KDE Connect** if discovery fails. Select the recipient and enable the clipboard plugin on both ends for two-way sync. Mesh disables sending password-marked content when enabling automatic sync. Some apps copy secrets without marking them.
4. Move the cursor into an editor on the other computer, type a test word and return across the opposite edge. If Lan Mouse cannot identify a unique running client, pause sharing before adjusting the layout.
5. Under **Screens**, choose one of six colors, use the palette for a custom color or select **Theme**. This preference stays on the current computer.

The plugin runs without the original Mesh agent. If the agent is installed and configured, the same widget also offers its optional Android screenshots, remote clipboard retrieval and mobile companion. These features require the separate agent. Choose one clipboard sync provider per pair. The agent controls its own sharing state.

## Optional screen synchronization

1. Open **Screens → Mesh sync** on both computers. If this is the first pairing, use **Copy my ID**, then use **Add the other PC** to enter that ID on the opposite machine. On the first machine, use **Add the other PC** and confirm the detected pairing request. If Syncthing has not detected the request, enter the second PC’s ID manually.
2. On one computer, choose **Send invitation** and select the other PC.
3. On the receiving computer, choose **Accept invitation** and select the sender. If the list is empty, wait a few seconds and check again.

Mesh creates the dedicated `~/MeshSync` folder on both computers and enables syncing. This flow uses the Syncthing HTTP API on loopback and starts the Syncthing user service as needed. You can also share the dedicated folder manually in Syncthing and enable it in Mesh. Without sync, choose opposite screen edges manually.

Mesh uses the dedicated `~/MeshSync` folder. Version 1.5.2 starts with sync turned off, including on systems that previously shared layouts through `~/Work`. Enable it separately on each device. Only share `~/MeshSync` with devices you trust to change screen positions. Existing records in Work can be left in place.

**Disable in Mesh only** stops applying incoming screen positions and checking for Mesh updates. The Syncthing share stays configured and can still transfer files placed in `~/MeshSync`. To stop transfers, select **Manage folder in Syncthing** in the Mesh panel. In Syncthing, find **MeshSync** and choose **Pause**, or choose **Edit → Remove** to unshare the folder on that computer. Repeat on the other computer if you want its share paused or removed too. Check the folder status in Syncthing before placing any files there.

Place the notebook above the desktop. The desktop uses the top edge and the notebook uses the bottom edge. **Screens aligned** means both computers recorded opposite edges for the same revision. This status can remain visible while a computer sleeps. A new edit waits for the other computer to confirm it.

Each side writes its version, edge, revision and origin to its own file under `.omarchy-mesh-sync`. The pair directory derives from the two IPv4 addresses. Higher revisions win. Ties prefer vertical layouts, then a stable device order. The layout files contain no clipboard data.

A local inotify watcher picks up incoming files. On a change, Mesh requests a scan of only the changed Mesh file through Syncthing’s local HTTP interface on 127.0.0.1. It reads the API key from the local Syncthing configuration for that request. Other configurations fall back to normal Syncthing delays. Mesh leaves project scan schedules alone.

## Signed local updates

Install 1.5.0 manually on both machines to migrate from Ed25519 to ML-DSA-65. Compare and confirm the new SHA-384 fingerprint. A previously trusted Ed25519 key does not carry over. Only install initial packages from a source you trust. Installations from a release archive use these signed updates.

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
