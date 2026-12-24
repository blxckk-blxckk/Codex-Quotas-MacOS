# Codex Quotas for macOS and Flipper Zero

See your five-hour and weekly Codex quotas, reset times, and active local tasks on a Flipper Zero connected to your Mac over USB or Bluetooth.

| Remaining quotas | Reset times | Active tasks |
| --- | --- | --- |
| ![Quota dashboard with sample values](docs/media/usb-quotas.png) | ![Quota reset countdowns](docs/media/usb-reset.png) | ![Tasks page with generic task labels](docs/media/ble-tasks.png) |

| Done | Failed | Stopped |
| --- | --- | --- |
| ![Done animation](docs/media/done.gif) | ![Failed animation](docs/media/failed.gif) | ![Stopped animation](docs/media/stopped.gif) |

## Download and install

**[Download Codex-Quotas-macOS-v1.6.0-rc.4.zip][zip]**

Use this release ZIP. GitHub’s automatically generated **Source code (zip)** omits the precompiled apps. The complete ZIP includes both Mac companions, setup, and all six Flipper app files (FAPs). No compilation or individual Python file downloads are required.

1. Unzip the download and keep the extracted files together.
2. Double-click **Set Up Codex Quotas.command**. Choose `usb`, `ble`, or `both`, and approve the installations you need. If setup cannot find Python, it offers to open Python.org for a supported macOS installer. Reopen setup after installing it. Sign in to Codex with your ChatGPT account when prompted.
3. Check your Flipper’s firmware in **Settings → About**. Choose the matching file in the ZIP’s **Firmware** folder or use the table below.
4. Connect the Flipper with a USB data cable. Use [qFlipper](https://flipper.net/pages/downloads) to copy the FAP to **SD Card → apps → Tools**, then quit qFlipper.
5. Follow the USB or Bluetooth steps below. **Keep the Mac companion running** while using the Flipper app.

## Individual Flipper downloads

| Firmware | USB | Bluetooth |
| --- | --- | --- |
| Official 1.4.3 | [USB for Official 1.4.3][usb143] | [Bluetooth for Official 1.4.3][ble143] |
| Official 1.5.1 | [USB for Official 1.5.1][usb151] | [Bluetooth for Official 1.5.1][ble151] |
| Momentum mntm-012 | [USB for Momentum mntm-012][usb-momentum] | [Bluetooth for Momentum mntm-012][ble-momentum] |

[SHA256SUMS.txt][checksums] covers the ZIP and all six FAPs.

## Connect over USB

1. On the Flipper, open **Apps → Tools → Codex Quotas** and leave the USB data cable connected.
2. On the Mac, double-click **Start Codex Quotas USB.command**. Press Return at the title-sharing prompt to use generic task labels.

## Connect over Bluetooth

1. On the Flipper, open **Apps → Tools → Codex Quotas BLE**, select **Bluetooth**, and press **OK**. Close any USB companion on the Mac.
2. Double-click **Start Codex Quotas Bluetooth.command**. Press Return for generic labels and allow Bluetooth access if macOS asks.
3. Select your `CQ-` device and click **Connect**. Enter the PIN shown on the Flipper if macOS asks. The companion tries the last connected device on its next launch. Use **Disconnect** to stop connection retries.

## Controls and features

- **Left / Right** cycles through remaining quota, used quota, and **Tasks**. DONE, FAILED, and STOPPED animations play on the Tasks page, then return to the task dashboard.
- **OK** switches a quota page to reset countdowns. Hold **OK** to switch between English and French. **Back** exits.
- Quotas and tasks update independently. A connection can be active while quotas are unavailable. A stale reading is the last valid reading.
- Local Codex tasks with session logs can appear with elapsed time. For ChatGPT desktop tasks, select **Work in → This computer**.

## Compatibility and testing

- Match the firmware family and version. RC4 builds passed SDK validation for Official 1.4.3 (API 87.1), Official 1.5.1 (API 88.2), and Momentum mntm-012 (API 87.1).
- RC4 was tested with simulated USB and Bluetooth traffic. RC4 pairing, live quota and task display, physical animation playback and vibration, and reconnects still need a physical Flipper test.
- Setup supports Python 3.11 through 3.14. Bluetooth requires Tk, which comes with the Python.org macOS installer. Intel Mac runtime compatibility remains unverified.

## Privacy

Generic **Codex task** labels are the default. Opt in at launch to share saved chat names for that session. The companion reads existing local session logs and keeps task state and queued notifications in memory. The Bluetooth companion stores the last device UUID locally for reconnecting. Codex CLI handles sign-in and quota retrieval. Use USB with a Mac and Flipper you trust.

## Troubleshooting

### macOS says it can’t verify the launcher

The RC4 ZIP uses unsigned Finder launchers. Verify the full ZIP against [SHA256SUMS.txt][checksums] before opening it. If macOS shows a verification warning for a launcher, dismiss it, then open **System Settings → Privacy & Security → Security** and choose **Open Anyway** for that file if offered. macOS may ask you to authenticate. [Apple’s instructions](https://support.apple.com/en-us/102445)

You can also run the verified scripts explicitly from Terminal. From the extracted folder, run setup, then run the launcher for the connection you chose:

```sh
/bin/bash "./Set Up Codex Quotas.command"
/bin/bash "./Start Codex Quotas Bluetooth.command"
```

For USB, use `/bin/bash "./Start Codex Quotas USB.command"` for the second command. To open Terminal in the extracted folder, type `cd ` in Terminal, drag the folder from Finder into Terminal, then press Return. Bluetooth access is a separate macOS permission. Approve it for Terminal or Python if macOS asks.

| What you see | What to try |
| --- | --- |
| Missing files or a setup error | Extract the complete ZIP again. Keep the launchers in the extracted folder. |
| Flipper missing over USB | Quit qFlipper and other companions. Open the Flipper app and reconnect a USB data cable. |
| Bluetooth scan or pairing fails | Open the Flipper app in Bluetooth mode. Allow Bluetooth for Terminal or Python under **Privacy & Security**, then click **Scan**. If an old bond is listed in macOS Bluetooth settings, forget it and pair again. |
| Quotas unavailable or stale | Check your internet connection and reopen setup to check Codex sign-in. |
| App incompatible | Check **Settings → About** and copy the matching FAP again. |

Use the [bug report form][issues] and remove chat names, pairing PINs, device IDs, paths and account details from any error text. Use the [security policy](SECURITY.md) for vulnerabilities.

## Updating and uninstalling

To update, quit the Mac companion and exit the Flipper app. Extract the new ZIP, rerun setup, and replace the old FAP in **SD Card → apps → Tools**.

To uninstall, quit the companion and remove the extracted folder and FAPs. To remove local configuration, delete **Codex Quotas** and **Codex Quotas BLE** from `~/Library/Application Support`, if present. To remove the Bluetooth bond, forget the device in macOS Bluetooth settings and remove **SD Card → apps_data → codex_quotas_ble** with qFlipper.

## Attribution and development

Based on [MrOlim7’s Codex Quotas](https://github.com/MrOlim7/codex-quotas-flipper), licensed under [GPL-3.0](LICENSE). See [third-party notices and artwork credits](third-party/README.md), the [changelog](CHANGELOG.md), and [build and test instructions](docs/BUILD.md).

[zip]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/Codex-Quotas-macOS-v1.6.0-rc.4.zip
[usb143]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-usb-official-1.4.3.fap
[ble143]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-ble-official-1.4.3.fap
[usb151]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-usb-official-1.5.1.fap
[ble151]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-ble-official-1.5.1.fap
[usb-momentum]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-usb-momentum-mntm-012.fap
[ble-momentum]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/codex_quotas-ble-momentum-mntm-012.fap
[checksums]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/v1.6.0-rc.4/SHA256SUMS.txt
[issues]: https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/issues/new?template=bug_report.yml
