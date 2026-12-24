"""Check README links and, when supplied, the built release asset directory."""

import argparse
from hashlib import sha256
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
FAPS = {
    f"codex_quotas-{transport}-{firmware}.fap"
    for transport in ("usb", "ble")
    for firmware in ("official-1.4.3", "official-1.5.1", "momentum-mntm-012")
}
REQUIRED = {
    "Set Up Codex Quotas.command", "Start Codex Quotas USB.command",
    "Start Codex Quotas Bluetooth.command", "macos/common.sh", "relay.py",
    "task_monitor.py", "ble_companion.py", "requirements.txt", "requirements-ble.txt",
    "README.md", "LICENSE", "SECURITY.md", "CHANGELOG.md",
    "docs/BUILD.md", "third-party/README.md",
    "source/flipper/application.fam", "source/flipper_ble/application.fam",
}
RELEASE_PATH = "https://github.com/blxckk-blxckk/Codex-Quotas-MacOS/releases/download/"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def check_readme():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^ )]+)\)", text) + re.findall(r"(?m)^\[[^\]]+\]: (\S+)", text)
    downloads = {}
    relative = set()
    for link in links:
        parsed = urlsplit(link)
        if link.startswith(RELEASE_PATH):
            version, name = link.removeprefix(RELEASE_PATH).split("/")
            downloads[name] = version
        elif not parsed.scheme and parsed.path:
            relative.add(unquote(parsed.path))
    require(len(set(downloads.values())) == 1, "README must link to one release version")
    version = next(iter(downloads.values()))
    archive = f"Codex-Quotas-macOS-{version}.zip"
    require(set(downloads) == FAPS | {archive, "SHA256SUMS.txt"}, "README release assets differ")
    for name in REQUIRED | relative:
        require((ROOT / name).is_file(), f"Missing source file: {name}")
    for launcher in re.findall(r"\*\*([^*\n]+\.command)\*\*", text):
        require(launcher in REQUIRED, f"Unknown launcher in README: {launcher}")
    return archive, relative


def check_assets(assets, archive, relative):
    packages = FAPS | {archive}
    require({path.name for path in assets.iterdir()} == packages | {"SHA256SUMS.txt"},
            "Release asset names differ")
    expected = {
        name: digest for digest, name in
        (entry.split() for entry in (assets / "SHA256SUMS.txt").read_text().splitlines())
    }
    require(set(expected) == packages, "Checksum manifest must cover each package")
    for name in packages:
        require(sha256((assets / name).read_bytes()).hexdigest() == expected[name],
                f"Checksum mismatch: {name}")
    with ZipFile(assets / archive) as package:
        require(package.testzip() is None, "ZIP failed its CRC check")
        prefix = "Codex-Quotas/"
        files = {item.filename for item in package.infolist() if not item.is_dir()}
        require(all(name.startswith(prefix) and ".." not in Path(name).parts for name in files), "Unexpected ZIP path")
        for name in REQUIRED | relative:
            item = package.getinfo(prefix + name)
            require(package.read(item) == (ROOT / name).read_bytes(), f"ZIP source differs: {name}")
            if name.endswith(".command"):
                require((item.external_attr >> 16) & 0o111, f"ZIP launcher is not executable: {name}")
        require({name.removeprefix(prefix + "Firmware/") for name in files
                 if name.startswith(prefix + "Firmware/")} == FAPS, "ZIP firmware file set differs")
        for name in FAPS:
            require(package.read(prefix + "Firmware/" + name) == (assets / name).read_bytes(),
                    f"ZIP firmware differs: {name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path)
    args = parser.parse_args()
    archive, relative = check_readme()
    if args.assets:
        check_assets(args.assets, archive, relative)
    print("Release references verified.")
