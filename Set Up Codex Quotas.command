#!/bin/bash
source "$(dirname -- "$0")/macos/common.sh"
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
