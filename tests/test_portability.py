from __future__ import annotations

import os
import plistlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class PortabilityTests(unittest.TestCase):
    def test_ds5_is_the_only_executable_at_repository_root(self) -> None:
        executables = sorted(
            path.name
            for path in PROJECT_ROOT.iterdir()
            if path.is_file() and os.access(path, os.X_OK)
        )
        self.assertEqual(executables, ["ds5"])

    def test_ds5_help_is_available_without_installation(self) -> None:
        result = subprocess.run(
            [str(PROJECT_ROOT / "ds5"), "--help"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("unified macOS lifecycle command", result.stdout)

    def test_example_config_is_safe_for_first_launch(self) -> None:
        config = yaml.safe_load((PROJECT_ROOT / "config.example.yaml").read_text(encoding="utf-8"))
        self.assertFalse(config["controller"]["control_enabled"])
        self.assertEqual(config["codex"]["cwd"], "~")

    def test_launchd_plist_uses_requested_project_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="DS5 repo with spaces ") as directory:
            root = Path(directory)
            output = root / "agent.plist"
            executable = root / ".runtime" / "Controller.app" / "Contents" / "MacOS" / "Controller"
            subprocess.run(
                [
                    sys.executable,
                    str(PROJECT_ROOT / "scripts" / "render_launchd.py"),
                    "--output", str(output),
                    "--label", "test.ds5",
                    "--executable", str(executable),
                    "--project-root", str(root),
                    "--path", "/usr/bin:/bin",
                    "--stdout-log", str(root / "stdout.log"),
                    "--stderr-log", str(root / "stderr.log"),
                ],
                check=True,
            )
            with output.open("rb") as handle:
                payload = plistlib.load(handle)
            self.assertEqual(payload["WorkingDirectory"], str(root))
            self.assertEqual(payload["ProgramArguments"], [str(executable), str(root)])

    def test_repository_files_do_not_contain_developer_home_path(self) -> None:
        excluded_parts = {".git", ".runtime", ".venv", ".playwright-cli", "data", "output", "__pycache__"}
        excluded_files = {"config.yaml"}
        developer_home = "/" + "/".join(("Users", "haozheli"))
        offenders = []
        for path in PROJECT_ROOT.rglob("*"):
            if not path.is_file() or path.name in excluded_files or excluded_parts.intersection(path.parts):
                continue
            if path.suffix.lower() in {".png", ".wav", ".pyc"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if developer_home in text:
                offenders.append(str(path.relative_to(PROJECT_ROOT)))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
