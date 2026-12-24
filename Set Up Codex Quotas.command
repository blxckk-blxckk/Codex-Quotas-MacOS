#!/bin/bash
set -euo pipefail
common="$(dirname -- "$0")/macos/common.sh"
if [[ ! -r "$common" ]]; then
    printf '%s\n' 'Missing macos/common.sh. Extract the complete release ZIP and keep its files together.' >&2
    exit 1
fi
source "$common"
mode="${1:-}"
if [[ -z "$mode" ]]; then
    printf '%s' 'Set up USB, Bluetooth, or both? Enter usb, ble, or both [both] '
    IFS= read -r mode
    mode="${mode:-both}"
fi
case "$mode" in
    usb) prepare_environment usb ;;
    ble) prepare_environment ble ;;
    both) prepare_environment usb; prepare_environment ble ;;
    *) printf '%s\n' 'Choose usb, ble, or both.'; exit 1 ;;
esac
prepare_codex
printf '%s\n' 'Setup complete. Install the matching Flipper app, then open the USB or Bluetooth launcher.'
