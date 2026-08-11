#!/usr/bin/env python3
from __future__ import annotations

import argparse
import plistlib
from pathlib import Path


def build_payload(args: argparse.Namespace) -> dict[str, object]:
    return {
        "Label": args.label,
        "ProgramArguments": [args.executable, args.project_root],
        "WorkingDirectory": args.project_root,
        "EnvironmentVariables": {
            "PYTHONPATH": args.project_root,
            "PYTHONUNBUFFERED": "1",
            "PATH": args.path,
        },
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 3,
        "ProcessType": "Interactive",
        "StandardOutPath": args.stdout_log,
        "StandardErrorPath": args.stderr_log,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a path-safe macOS LaunchAgent plist")
    parser.add_argument("--output", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--executable", required=True)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--path", required=True)
    parser.add_argument("--stdout-log", required=True)
    parser.add_argument("--stderr-log", required=True)
    args = parser.parse_args()

    output = Path(args.output).expanduser().resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as handle:
        plistlib.dump(build_payload(args), handle, sort_keys=False)


if __name__ == "__main__":
    main()
