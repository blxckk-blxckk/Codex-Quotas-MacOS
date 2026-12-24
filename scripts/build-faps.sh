#!/bin/bash
set -euo pipefail
if [[ $# -ne 4 ]]; then
    echo 'Usage: build-faps.sh OUTPUT_DIRECTORY OFFICIAL_1_4_3_UFBT_HOME OFFICIAL_1_5_1_UFBT_HOME MOMENTUM_UFBT_HOME' >&2
    exit 2
fi
mkdir -p "$1"
output="$(cd "$1" && pwd)"
official="$(cd "$2" && pwd)"
official_current="$(cd "$3" && pwd)"
momentum="$(cd "$4" && pwd)"
ufbt="$(command -v ufbt)"
cd "$(dirname "$0")/.."

build() {
    local sdk="$1" name="$2" version="$3" flavour="$4" directory="$5" app="$6"
    # uFBT records direct URL deployments as "unknown". The vendor package
    # itself supplies the versioned f7 update directory.
    if [[ ! -d "$sdk/current/f7-update-$version" ]] ||
       ! grep -Eq '"hw_target"[[:space:]]*:[[:space:]]*"f7"' "$sdk/current/ufbt_state.json"; then
        echo "Expected the $name $version SDK in the supplied uFBT home." >&2
        exit 1
    fi
    (cd "$directory" && UFBT_HOME="$sdk" "$ufbt" &&
        "$sdk/toolchain/current/bin/arm-none-eabi-objcopy" --remove-section=.gnu_debuglink \
            "dist/$app.fap" "$output/codex_quotas-$flavour-$name-$version.fap")
}
build "$official" official 1.4.3 usb source/flipper codex_quotas
build "$official" official 1.4.3 ble source/flipper_ble codex_quotas_ble
build "$official_current" official 1.5.1 usb source/flipper codex_quotas
build "$official_current" official 1.5.1 ble source/flipper_ble codex_quotas_ble
build "$momentum" momentum mntm-012 usb source/flipper codex_quotas
build "$momentum" momentum mntm-012 ble source/flipper_ble codex_quotas_ble
