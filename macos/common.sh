#!/bin/bash
# Shared by the Finder launchers. The checkout can be moved or kept anywhere.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export PATH="$HOME/.local/bin:$HOME/.codex/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
export PYTHONDONTWRITEBYTECODE=1
support="$HOME/Library/Application Support/Codex Quotas"

ask() {
    local answer
    printf '%s [y/N] ' "$1"
    IFS= read -r answer || return 1
    [[ "$answer" == [yY] || "$answer" == [yY][eE][sS] ]]
}

require_files() {
    local file
    for file in "$@"; do
        if [[ ! -f "$file" || ! -r "$file" ]]; then
            printf 'Missing required file: %s. Extract the complete release ZIP again.\n' "$file" >&2
            return 1
        fi
    done
}

find_python() {
    local mode="$1" candidate directory check
    check='import sys, ensurepip, venv; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 14)))'
    if [[ "$mode" == ble ]]; then
        check="import _tkinter, tkinter; $check"
    fi
    local -a directories
    IFS=: read -r -a directories <<< "$PATH"
    for directory in "${directories[@]}" /Library/Frameworks/Python.framework/Versions/*/bin; do
        for candidate in "$directory"/python3 "$directory"/python3.{14,13,12,11}; do
            [[ -x "$candidate" && "$candidate" != /usr/bin/python3 ]] || continue
            if "$candidate" -c "$check" 2>/dev/null; then
                printf '%s\n' "$candidate"
                return
            fi
        done
    done
    return 1
}

prepare_environment() {
    local mode="$1" python requirements imports fingerprint
    environment="$support/python-$mode"
    if [[ "$mode" == usb ]]; then
        requirements=requirements.txt
        imports="import serial"
        require_files relay.py task_monitor.py "$requirements"
    else
        requirements=requirements-ble.txt
        imports="import bleak, tkinter"
        require_files ble_companion.py relay.py task_monitor.py "$requirements"
    fi
    fingerprint=$(shasum -a 256 "$requirements")
    if [[ -x "$environment/bin/python" && -f "$environment/.requirements" ]] &&
       [[ "$(cat "$environment/.requirements")" == "$fingerprint" ]] &&
       "$environment/bin/python" -c "import sys; $imports; sys.exit(not ((3, 11) <= sys.version_info[:2] <= (3, 14)))" >/dev/null 2>&1; then
        return
    fi
    if ! python=$(find_python "$mode"); then
        printf '%s\n' 'No supported Python (3.11 through 3.14) with venv and pip was found.' >&2
        if [[ "$mode" == ble ]]; then
            printf '%s\n' 'Bluetooth also needs Tk. The Python.org macOS installer includes it.' >&2
        fi
        if ask 'Open the official Python download page?'; then
            open 'https://www.python.org/downloads/macos/'
        fi
        printf '%s\n' 'Install a supported Python from Python.org, then reopen this launcher.' >&2
        return 1
    fi
    ask "Install or refresh the private Python environment for $mode from PyPI?" || return 1
    umask 077
    mkdir -p "$support"
    rm -f -- "$environment/.requirements"
    "$python" -m venv "$environment" || {
        printf '%s\n' 'Python setup failed. Reinstall Python from Python.org, then rerun setup.'
        return 1
    }
    "$environment/bin/python" -m pip --isolated install --disable-pip-version-check --no-cache-dir --only-binary=:all: -r "$requirements" || {
        printf '%s\n' 'Dependency installation failed. Check your internet connection and rerun setup.'
        return 1
    }
    if ! "$environment/bin/python" -c "$imports"; then
        printf '%s\n' 'Installed dependencies could not be loaded. Check Python and rerun setup.' >&2
        return 1
    fi
    printf '%s\n' "$fingerprint" > "$environment/.requirements"
}

prepare_codex() {
    local installer
    if ! command -v codex >/dev/null; then
        ask 'Install Codex CLI using the official OpenAI installer?' || return 1
        installer=$(mktemp -t codex-quotas-install)
        if ! curl --proto '=https' --tlsv1.2 -fsSL https://chatgpt.com/codex/install.sh -o "$installer" ||
           ! /bin/sh "$installer"; then
            rm -f -- "$installer"
            printf '%s\n' 'Codex installation failed. Check your internet connection and rerun setup.'
            return 1
        fi
        rm -f -- "$installer"
        hash -r
    fi
    if ! command -v codex >/dev/null; then
        printf '%s\n' 'Codex CLI could not be found. Follow https://learn.chatgpt.com/docs/codex/cli and reopen setup.'
        return 1
    fi
    if ! codex login status >/dev/null 2>&1; then
        printf '%s\n' 'Sign in using the ChatGPT account whose Codex quotas you want to see.'
        ask 'Start Codex sign-in now?' || return 1
        codex login && codex login status || {
            printf '%s\n' 'Codex sign-in did not finish. Run setup again to retry.'
            return 1
        }
    fi
}

launch_companion() {
    local mode="$1" program="$2"
    prepare_environment "$mode"
    prepare_codex
    if ask 'Share saved Codex chat names with the Flipper for this launch? The default is generic task labels.'; then
        exec "$environment/bin/python" "$program" --share-task-titles
    fi
    exec "$environment/bin/python" "$program"
}
