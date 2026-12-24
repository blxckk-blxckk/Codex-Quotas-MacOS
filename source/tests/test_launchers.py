import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
LAUNCHERS = sorted(ROOT.glob("*.command"))


class LauncherTests(unittest.TestCase):
    def test_each_launcher_fails_when_common_is_missing(self):
        with tempfile.TemporaryDirectory(prefix="Codex Quotas ") as folder:
            for launcher in LAUNCHERS:
                with self.subTest(launcher=launcher.name):
                    target = Path(folder) / launcher.name
                    shutil.copy2(launcher, target)
                    result = subprocess.run([target], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("Missing macos/common.sh", result.stderr)
                    self.assertNotIn("Setup complete", result.stdout)

    def test_setup_fails_when_a_required_file_is_missing(self):
        with tempfile.TemporaryDirectory(prefix="Codex Quotas ") as folder:
            root = Path(folder)
            shutil.copytree(ROOT / "macos", root / "macos")
            launcher = root / "Set Up Codex Quotas.command"
            shutil.copy2(ROOT / launcher.name, launcher)
            result = subprocess.run([launcher, "both"], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Missing required file: relay.py", result.stderr)
            self.assertNotIn("Setup complete", result.stdout)

    def test_usb_python_does_not_require_tk(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            python = root / "python3"
            python.write_text('#!/bin/bash\n[[ "$2" != *"_tkinter"* ]]\n')
            python.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c", 'source macos/common.sh; PATH="$1"; find_python usb', "bash", folder],
                cwd=ROOT, env=os.environ, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), str(python))

    def test_failed_dependency_install_does_not_write_success_marker(self):
        with tempfile.TemporaryDirectory(prefix="Codex Quotas ") as folder:
            root = Path(folder)
            python = root / "python3"
            python.write_text(
                '#!/bin/bash\n'
                'mkdir -p "$3/bin"\n'
                'printf "#!/bin/bash\\nexit 1\\n" > "$3/bin/python"\n'
                'chmod +x "$3/bin/python"\n'
            )
            python.chmod(0o755)
            result = subprocess.run(
                ["bash", "-c",
                 'source macos/common.sh; fixture="$1"; '
                 'find_python() { printf "%s\\n" "$fixture"; }; '
                 'prepare_environment usb; echo "Setup complete"', "bash", str(python)],
                cwd=ROOT, env={**os.environ, "HOME": folder}, input="y\n",
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("Setup complete", result.stdout)
            self.assertIn("Dependency installation failed", result.stdout)
            self.assertFalse((root / "Library/Application Support/Codex Quotas/python-usb/.requirements").exists())
