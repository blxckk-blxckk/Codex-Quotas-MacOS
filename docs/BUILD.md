# Rebuild and test Codex Quotas

The corresponding source for both FAPs is included under `source`. The Bluetooth app compiles the same quota parser and dashboard as the USB app. Both use the platform APIs supplied by the firmware.

## Firmware

Install [uFBT 0.2.6](https://pypi.org/project/ufbt/0.2.6/) in a Python virtual environment. Place the three SDKs in separate uFBT homes. Select the version-specific SDK packages supplied with [official 1.4.3 SDK](https://update.flipperzero.one/builds/firmware/1.4.3/flipper-z-f7-sdk-1.4.3.zip), [official 1.5.1 SDK](https://update.flipperzero.one/builds/firmware/1.5.1/flipper-z-f7-sdk-1.5.1.zip), and [Momentum mntm-012](https://github.com/Next-Flip/Momentum-Firmware/releases/tag/mntm-012). Pass the SDK ZIP as `--hw-target f7 --local` or the vendor's SDK download URL as `--url`.

```sh
UFBT_HOME="$PWD/.ufbt/official-1.4.3" ufbt update --hw-target f7 --url https://update.flipperzero.one/builds/firmware/1.4.3/flipper-z-f7-sdk-1.4.3.zip
UFBT_HOME="$PWD/.ufbt/official-1.5.1" ufbt update --hw-target f7 --url https://update.flipperzero.one/builds/firmware/1.5.1/flipper-z-f7-sdk-1.5.1.zip
UFBT_HOME="$PWD/.ufbt/momentum" ufbt update --hw-target f7 --url "$MOMENTUM_SDK_URL"
./scripts/build-faps.sh ./dist .ufbt/official-1.4.3 .ufbt/official-1.5.1 .ufbt/momentum
```

The generated FAPs are in `dist`. The release script removes the debug-link section so its checksum cannot depend on an external debug file or the local build path. The firmware SDK validates imported symbols for each build. The release download includes the SDK-generated FAPs with debug sections removed. Debug ELF files and device firmware stay in the build environment.

## Host regression tests

Run from the source root with Python 3.11 or newer and a C compiler. The tests use temporary files, simulated Codex responses, a serial loopback, and mocked Bluetooth operations.

```sh
python3 -m unittest discover -s source/tests -v
clang -g -Wall -Wextra -Werror -fsanitize=address,undefined -fno-sanitize-recover=all \
  source/tests/protocol_boundaries.c source/flipper/quota_protocol.c \
  source/flipper_ble/ble_protocol.c -o /tmp/codex-quotas-protocol-tests
/tmp/codex-quotas-protocol-tests
```

## Reproduce the previews

With Pillow and a C compiler installed, check out the U8g2 version linked in the [third-party notices](../third-party/README.md), then pass its `csrc` folder to the renderer.

```sh
python3 source/screenshots/render.py /path/to/u8g2/csrc docs/media
```
