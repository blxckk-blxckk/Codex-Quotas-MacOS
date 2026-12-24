#!/bin/bash
set -euo pipefail
common="$(dirname -- "$0")/macos/common.sh"
if [[ ! -r "$common" ]]; then
    printf '%s\n' 'Missing macos/common.sh. Extract the complete release ZIP and keep its files together.' >&2
    exit 1
fi
source "$common"
launch_companion ble ble_companion.py
