# Codex Quotas for Flipper Zero

**[Download the latest release](https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/latest)** for the Mac companion and firmware-specific Flipper apps.

This project is a modified fork of [MrOlim7’s Codex Quotas](https://github.com/MrOlim7/codex-quotas-flipper). Use this fork’s downloads with its USB and Bluetooth Mac companions.

See how much of your five-hour and weekly Codex quota is left, when each window resets, and which local Codex tasks are running. The Mac companion reads quotas through your signed-in Codex CLI and sends display data directly to your Flipper Zero over USB or Bluetooth.

![Flipper dashboard showing quota bars with sample values](docs/media/usb-quotas.png)
![Flipper dashboard showing sample reset times](docs/media/usb-reset.png)
![Bluetooth task screen showing two generic task labels](docs/media/ble-tasks.png)

| Done | Stopped | Failed |
| --- | --- | --- |
| ![Done animation](docs/media/done.gif) | ![Stopped animation](docs/media/stopped.gif) | ![Failed animation](docs/media/failed.gif) |

## What you need

- A Mac, internet access during setup and quota retrieval, and a ChatGPT account with Codex access. See the tested Mac configurations below.
- A Flipper Zero with a microSD card, a USB cable that carries data, and a listed firmware version. The USB cable is also used for the first Bluetooth app installation.
- [qFlipper](https://flipper.net/pages/downloads) on the Mac to copy the Flipper app to the microSD card.

## Set up the Mac companion

1. Download and unzip **Codex-Quotas-macOS.zip** from the GitHub release. Move the extracted folder somewhere you can find it again.
2. Double-click **Set Up Codex Quotas.command**. A Terminal window displays prompts. Choose `usb`, `ble`, or `both`, then type `y` to approve each installation you want. The script creates separate Python environments for USB and Bluetooth and offers to install the official Codex CLI if it is missing.
3. If setup opens Python.org, download and run the macOS **64-bit universal2 installer** for Python 3.11 or later. Open the setup script again after the installer finishes. When setup offers Codex sign-in, choose **Sign in with ChatGPT** and use the account whose quotas you want to see.

The launcher opens Terminal automatically. Run the setup and launchers from the extracted folder so they can find the companion files. If macOS blocks a launcher, confirm you extracted it from the release you intended to use. After the first attempt, open **System Settings → Privacy & Security** and use **Open Anyway** if macOS offers it. Setup requires an internet connection for downloads and sign-in.

## USB quick start

1. Check the firmware version in **Settings → About** on your Flipper Zero. In the download’s **Firmware** folder, pick the `codex_quotas-usb-…fap` file that matches the firmware in the table below.
2. Connect the Flipper Zero with a USB data cable. In [qFlipper](https://flipper.net/pages/downloads), open the file manager and copy the FAP into **SD Card → apps → Tools**. Leave one version of each app in that folder.
3. Quit qFlipper. On the Flipper, open **Apps → Tools → Codex Quotas**. If needed, unplug and reconnect the USB cable while the app is open.
4. On the Mac, double-click **Start Codex Quotas USB.command**. Press Return at the title-sharing prompt to use generic labels. The companion finds the Flipper and waits for the app to respond. Keep the launcher window open while using the app. Press Back on the Flipper to exit the dashboard before reopening qFlipper.

## Bluetooth quick start

1. Install the matching `codex_quotas-ble-…fap` from the download’s **Firmware** folder into the same **SD Card → apps → Tools** folder using qFlipper.
2. Quit qFlipper and any USB companion. Open **Apps → Tools → Codex Quotas BLE** on the Flipper. Select **Bluetooth** with the arrow keys and press **OK**.
3. Double-click **Start Codex Quotas Bluetooth.command** on the Mac. At the title-sharing prompt, press Return to use generic labels. Allow Bluetooth access if macOS asks.
4. The companion scans on startup or tries the device that connected last time. For a first connection, select your `CQ-` Flipper, click **Connect**, and enter the PIN shown on the device when macOS asks. **Disconnect** pauses retries. Reopen the Bluetooth dashboard and click **Scan** to select a different device.

Use Left or Right on the Flipper to switch between remaining, used, and active-task views. Press OK on a quota view to show reset times. Hold OK to switch between English and French. Press Back to exit.

## Compatibility

| Flipper Zero firmware | USB file | Bluetooth file | Candidate verification |
| --- | --- | --- | --- |
| Official 1.5.1, API 88.2 | `codex_quotas-usb-official-1.5.1.fap` | `codex_quotas-ble-official-1.5.1.fap` | Build verified only. USB and Bluetooth operation is untested on this firmware. |
| Official 1.4.3, API 87.1 | `codex_quotas-usb-official-1.4.3.fap` | `codex_quotas-ble-official-1.4.3.fap` | Build verified only. USB and Bluetooth operation is untested on this firmware. |
| Momentum mntm-012, API 87.1 | `codex_quotas-usb-momentum-mntm-012.fap` | `codex_quotas-ble-momentum-mntm-012.fap` | USB live quota connection tested. Bluetooth live quotas, task timer, all three completion animations, and reconnection tested with an existing bond. Fresh pairing, USB screen playback, and ChatGPT desktop named task verification confirmed on the physical device. |

Match the firmware family and version as well as the API number. The official-firmware downloads are evaluation builds. Other firmware versions are untested.

| Mac | Verification |
| --- | --- |
| Apple Silicon | Setup and runtime verified on macOS 27.3 with Python 3.14.3. Other macOS and Python versions are untested. |
| Intel | The Python installer and macOS bridge wheels offer Intel builds. The companion is untested on Intel. |

## Privacy

The default label for active and completed tasks is **Codex task**. Each launcher offers an opt-in for that run. With opt-in, the companion can send saved chat names that differ from the prompt and preview fields. While title sharing is enabled, the companion refreshes saved names for active tasks, including renames made during a run. If Codex displays the first message as a heading, give the chat an explicit name in Codex to share it. The companion uses a generic label when there is no saved name. Use generic labels when names contain private information. USB uses a local compatibility handshake over a trusted physical cable. Use USB only with a Mac and Flipper you trust.

Task monitoring reads existing local Codex session files. Task state, timers, and pending status notifications live in memory. For a Codex task from the ChatGPT desktop app, choose **Work in → This computer**. Local and worktree tasks can appear when Codex writes a local session log. Cloud-only or ephemeral sessions without local logs cannot appear here. The Bluetooth companion remembers the last successful device UUID in `~/Library/Application Support/Codex Quotas BLE/device.json` for reconnection. macOS and the Flipper manage Bluetooth bonds. Codex CLI handles sign-in and quota retrieval with OpenAI.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| **Codex CLI missing** or a sign-in prompt | Reopen **Set Up Codex Quotas.command**. Approve the Codex CLI installation or start sign-in, then open your companion. |
| USB device missing or app did not respond | Use a data cable and a direct USB port. Quit qFlipper and any other companion, open **Codex Quotas** on the Flipper, and reconnect the cable. |
| Bluetooth scan is empty | Select **Bluetooth** in the Flipper app and keep the dashboard open. Turn Bluetooth on in macOS and allow the requesting app in **System Settings → Privacy & Security → Bluetooth**. Then click **Scan**. |
| Bluetooth pairing or reconnect keeps failing | Click **Disconnect**, reopen the Flipper app in Bluetooth mode, and click **Scan**. If macOS holds an old bond, forget the companion device in Bluetooth settings if it is listed, then try pairing again with the PIN shown on the Flipper. |
| Quotas unavailable or stale | Reopen setup to check Codex sign-in. Confirm your Mac is online. The Flipper keeps the last reading marked stale until fresh data arrives. |
| No active tasks | Start a local Codex task with session logging enabled. The display only shows tasks the companion can observe locally. |
| Flipper reports an incompatible app | Check the firmware family and version in **Settings → About**, then replace the FAP with the matching build. |

If you report a problem, include the firmware family and version, transport, macOS version, Python version and the relevant error text. Remove chat names, serial paths, Bluetooth names and UUIDs, pairing PINs, and account or home-folder information before sharing logs.

## Update or uninstall

To update, close both Mac companions and exit the Flipper app. Replace the old extracted Mac folder with the new one, rerun setup, then replace the FAP in **SD Card → apps → Tools** using qFlipper. Check the compatibility table again if you updated the Flipper firmware.

To uninstall, quit the companions and move the extracted Mac folder to Trash. In Finder, choose **Go → Go to Folder** and open `~/Library/Application Support`. Move **Codex Quotas** and **Codex Quotas BLE** to Trash if present. In qFlipper, delete the app FAPs from **SD Card → apps → Tools**. To remove the app's Bluetooth bond, forget the companion device in macOS Bluetooth settings and remove **SD Card → apps_data → codex_quotas_ble** in qFlipper. Python and Codex CLI are shared dependencies you can keep for other projects.

[Changes in this release](CHANGELOG.md) · [Build and test from source](docs/BUILD.md) · [Attribution and third-party notices](third-party/README.md) · [GPL-3.0 licence](LICENSE)
