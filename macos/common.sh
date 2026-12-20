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

find_python() {
    local candidate
    for candidate in /Library/Frameworks/Python.framework/Versions/*/bin/python3 "$(command -v python3 || true)"; do
        [[ -x "$candidate" && "$candidate" != /usr/bin/python3 ]] || continue
        if "$candidate" -c 'import sys, ensurepip, _tkinter; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
            printf '%s\n' "$candidate"
            return
        fi
    done
    return 1
}

prepare_environment() {
    local mode="$1" python requirements fingerprint
    environment="$support/python-$mode"
    requirements=requirements.txt
    [[ "$mode" == usb ]] || requirements=requirements-ble.txt
    if ! python=$(find_python); then
        printf '%s\n' 'Install Python 3.11 or later using the macOS installer from Python.org.'
        if ask 'Open the official Python download page?'; then
            open 'https://www.python.org/downloads/macos/'
        fi
        printf '%s\n' 'After installing Python, double-click this launcher again.'
        return 1
    fi
    fingerprint=$(shasum -a 256 "$requirements")
    if [[ -x "$environment/bin/python" && -f "$environment/.requirements" ]] &&
       [[ "$(cat "$environment/.requirements")" == "$fingerprint" ]] &&
       "$environment/bin/python" -c 'import serial' >/dev/null 2>&1; then
        if [[ "$mode" == usb ]] || "$environment/bin/python" -c 'import bleak, tkinter' >/dev/null 2>&1; then
            return
        fi
    fi
    ask "Install or refresh the private Python environment for $mode from PyPI?" || return 1
    umask 077
    mkdir -p "$support"
    "$python" -m venv "$environment" || {
        printf '%s\n' 'Python setup failed. Reinstall Python from Python.org, then rerun setup.'
        return 1
    }
    "$environment/bin/python" -m pip --isolated install --disable-pip-version-check --only-binary=:all: -r "$requirements" || {
        printf '%s\n' 'Dependency installation failed. Check your internet connection and rerun setup.'
        return 1
    }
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
