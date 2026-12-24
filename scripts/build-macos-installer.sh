#!/bin/bash
set -euo pipefail

usage() {
    printf '%s\n' 'Usage: build-macos-installer.sh RELEASE_ZIP PACKAGE_VERSION OUTPUT.pkg [--unsigned]' >&2
    exit 2
}

[[ $# -eq 3 || ( $# -eq 4 && "$4" == --unsigned ) ]] || usage
archive="$1"
version="$2"
output="$3"
[[ -f "$archive" && "$version" =~ ^[0-9]+([.][0-9]+)*$ ]] || usage
[[ "$output" == *.pkg && ! -e "$output" && ! -L "$output" ]] || usage

signing=()
if [[ $# -eq 3 ]]; then
    : "${MACOS_INSTALLER_IDENTITY:?Set a Developer ID Installer signing identity}"
    : "${MACOS_NOTARY_PROFILE:?Set a notarytool Keychain profile}"
    signing=(--sign "$MACOS_INSTALLER_IDENTITY" --timestamp)
fi

stage="$(mktemp -d)"
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$stage"' EXIT
python3 - "$archive" "$stage" <<'PY'
from pathlib import Path, PurePosixPath
import stat
import sys
from zipfile import ZipFile

with ZipFile(sys.argv[1]) as archive:
    names = set()
    for entry in archive.infolist():
        name = PurePosixPath(entry.filename)
        if (len(name.parts) == 0 or name.parts[0] != "Codex-Quotas" or
                ".." in name.parts or stat.S_ISLNK(entry.external_attr >> 16) or
                name in names):
            raise SystemExit("Unexpected path, symlink, or duplicate in release ZIP")
        names.add(name)
    if archive.testzip() is not None:
        raise SystemExit("Release ZIP failed its integrity check")
    stage = Path(sys.argv[2])
    for entry in archive.infolist():
        target = stage / entry.filename
        if entry.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(entry))
            target.chmod(0o755 if (entry.external_attr >> 16) & 0o111 else 0o644)
PY
payload="$stage/Codex-Quotas"
for launcher in 'Set Up Codex Quotas.command' 'Start Codex Quotas USB.command' 'Start Codex Quotas Bluetooth.command'; do
    [[ -f "$payload/$launcher" && -x "$payload/$launcher" ]] || {
        printf 'Missing or non-executable launcher: %s\n' "$launcher" >&2
        exit 1
    }
done
test -f "$payload/macos/common.sh"

package="$stage/Codex-Quotas.pkg"
/usr/bin/pkgbuild --root "$payload" --install-location '/Applications/Codex Quotas' \
    --identifier io.github.blxckk-blxckk.codex-quotas-macos --version "$version" \
    ${signing[@]+"${signing[@]}"} "$package"

if [[ $# -eq 3 ]]; then
    /usr/bin/xcrun notarytool submit "$package" --keychain-profile "$MACOS_NOTARY_PROFILE" --wait
    /usr/bin/xcrun stapler staple "$package"
    /usr/bin/xcrun stapler validate "$package"
    /usr/sbin/pkgutil --check-signature "$package"
    /usr/sbin/spctl --assess --type install --verbose "$package"
fi
mv -n -- "$package" "$output"
test ! -e "$package"
