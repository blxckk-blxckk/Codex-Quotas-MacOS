# Attribution and dependency notices

[Codex Quotas for Flipper Zero](https://github.com/MrOlim7/codex-quotas-flipper) was originally developed by MrOlim7 (OlimDev). The USB FAP manifest, project licence and catalogue materials retain that attribution. The Mac relay, firmware, application icon and original screenshot-renderer approach derive from the upstream GPL-3.0 project.

This release modifies macOS USB discovery and reconnection, adds an authenticated Bluetooth companion and FAP, reads local task lifecycle events, makes title sharing opt-in, hardens the shared protocol parser, adds completion animations, and supplies setup, launch, test and packaging scripts. The complete modified application source travels with the FAPs in the macOS download, including the bitmap headers and screenshot renderer.

[Dr. Mosfet's Codex Monitor](https://github.com/kamylwnb/codex-monitor) and the credited Kota lineage were consulted as design references. The BLE transport here uses Flipper SDK calls and the accompanying source is in `source/flipper_ble`. [Lopaka](https://lopaka.app/) was used for the completion artwork exports. See the [original artwork, licences and modification notices](animation-artwork/README.md). The renderable animation sources are `source/flipper/*_animation.h`.

| Component | Notice | Corresponding upstream source |
| --- | --- | --- |
| pySerial 3.5 | [BSD-3-Clause](pySerial.txt) | [pySerial v3.5](https://github.com/pyserial/pyserial/tree/v3.5) |
| Bleak 3.1.0 | [MIT](Bleak.txt) | [Bleak 3.1.0 source distribution](https://pypi.org/project/bleak/3.1.0/#files) |
| PyObjC 13.1 | [MIT](PyObjC.txt) | [PyObjC upstream](https://github.com/ronaldoussoren/pyobjc), including Cocoa, CoreBluetooth and libdispatch bindings |
| U8g2 and fonts for the preview renderer | [U8g2 and font notices](U8g2.txt) | [U8g2 snapshot used for previews](https://github.com/olikraus/u8g2/tree/761f68c0858aa370b4361d81ab8c4c452e76582e) |

The previews use Helvetica Bold 8 (Adobe and Digital Equipment Corporation) and [HaxrCorp 4089](https://fontstruct.com/fontstructions/show/192981/haxrcorp_4089) by sahwar. See the X11 font notices in [U8g2.txt](U8g2.txt) and the [CC BY-SA 3.0 terms](CC-BY-SA-3.0.txt) for HaxrCorp. U8g2 converts those fonts to bitmap glyphs for rendering. The firmware itself uses the resident Flipper fonts via the platform Canvas API.

The launcher installs Python dependencies from PyPI after consent. The project downloads contain the companion and application source, visual previews, and firmware-specific applications. The Python runtime, third-party wheels, Codex CLI, uFBT toolchain, and Flipper operating system are obtained separately from their respective publishers.
