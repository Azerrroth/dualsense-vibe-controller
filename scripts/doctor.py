#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import platform
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import hid
import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from vibe_controller import __version__


CONFIG_PATH = PROJECT_ROOT / "config.yaml"
RUNTIME_STATUS = PROJECT_ROOT / ".runtime" / "native-permissions.json"
STATE_URL = "http://127.0.0.1:8765/api/state"


@dataclass
class Check:
    level: str
    name: str
    detail: str


class Doctor:
    def __init__(self, skip_hardware: bool = False):
        self.skip_hardware = skip_hardware
        self.checks: list[Check] = []

    def add(self, level: str, name: str, detail: str) -> None:
        self.checks.append(Check(level, name, detail))

    def run(self) -> list[Check]:
        self.system()
        config = self.config()
        self.toolchain()
        self.python_runtime()
        if not self.skip_hardware and config:
            self.controller(config)
            self.audio(config)
        self.service()
        self.permissions()
        return self.checks

    def system(self) -> None:
        if platform.system() != "Darwin":
            self.add("FAIL", "macOS", f"unsupported system: {platform.system()}")
            return
        version = platform.mac_ver()[0] or "unknown"
        self.add("PASS", "macOS", f"{version} / {platform.machine()}")

    def config(self) -> dict[str, Any] | None:
        if not CONFIG_PATH.is_file():
            self.add("FAIL", "config", "config.yaml missing; run ./install.sh")
            return None
        try:
            data = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("root must be a mapping")
        except Exception as exc:
            self.add("FAIL", "config", str(exc))
            return None
        self.add("PASS", "config", str(CONFIG_PATH))
        return data

    def toolchain(self) -> None:
        for command in ("swiftc", "clang"):
            result = subprocess.run(
                ["xcrun", "--find", command], capture_output=True, text=True, check=False
            )
            if result.returncode == 0:
                self.add("PASS", command, result.stdout.strip())
            else:
                self.add("FAIL", command, "run: xcode-select --install")
        ffmpeg = shutil.which("ffmpeg")
        self.add("PASS" if ffmpeg else "FAIL", "ffmpeg", ffmpeg or "install with Homebrew")

    def python_runtime(self) -> None:
        version = ".".join(map(str, sys.version_info[:3]))
        self.add("PASS", "Python venv", f"{version} / {sys.executable}")
        for module in ("hid", "yaml"):
            try:
                imported = __import__(module)
                module_version = getattr(imported, "__version__", "installed")
                self.add("PASS", f"Python {module}", str(module_version))
            except ImportError as exc:
                self.add("FAIL", f"Python {module}", str(exc))

    def controller(self, config: dict[str, Any]) -> None:
        controller = config.get("controller", {})
        vendor_id = int(controller.get("vendor_id", 0x054C))
        product_id = int(controller.get("product_id", 0x0CE6))
        devices = hid.enumerate(vendor_id, product_id)
        usb = [item for item in devices if item.get("bus_type") == 1]
        bluetooth = [item for item in devices if item.get("bus_type") == 2]
        if usb:
            product = usb[0].get("product_string") or "DualSense"
            self.add("PASS", "DualSense USB HID", f"{product}; devices={len(usb)}")
        else:
            suffix = f"; Bluetooth-only={len(bluetooth)}" if bluetooth else ""
            self.add("FAIL", "DualSense USB HID", f"VID 054C / PID 0CE6 not found{suffix}")

    def audio(self, config: dict[str, Any]) -> None:
        wanted = str(config.get("audio", {}).get("device_name", "DualSense Wireless Controller"))
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            return
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        names = []
        in_audio = False
        for line in (result.stderr + result.stdout).splitlines():
            if "AVFoundation audio devices:" in line:
                in_audio = True
                continue
            if in_audio:
                match = re.search(r"\[\d+\]\s+(.+)$", line)
                if match:
                    names.append(match.group(1).strip())
        if wanted in names:
            self.add("PASS", "DualSense USB audio", wanted)
        else:
            self.add("FAIL", "DualSense USB audio", f"not found; available={names or 'none'}")

    def service(self) -> None:
        try:
            with urllib.request.urlopen(STATE_URL, timeout=2) as response:
                state = json.load(response)
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            self.add("WARN", "service", "not running; start with ./service.sh start")
            return
        controller = state.get("controller", {})
        audio = state.get("audio", {})
        keyboard = state.get("keyboard", {})
        service_version = str(state.get("service", {}).get("version", "unknown"))
        self.add(
            "PASS" if service_version == __version__ else "FAIL",
            "service version",
            f"running={service_version}; repository={__version__}",
        )
        if controller.get("connected") and controller.get("transport") == "USB":
            self.add("PASS", "service controller", controller.get("product", "connected"))
        else:
            self.add("FAIL", "service controller", "service does not see a USB controller")
        self.add(
            "PASS" if audio.get("available") else "FAIL",
            "service microphone",
            audio.get("device_name") or audio.get("error") or "unavailable",
        )
        self.add(
            "PASS" if keyboard.get("accessibility_granted") else "WARN",
            "Accessibility",
            "granted" if keyboard.get("accessibility_granted") else "approval required",
        )

    def permissions(self) -> None:
        if not RUNTIME_STATUS.is_file():
            self.add("WARN", "native permissions", "status unavailable until first service start")
            return
        try:
            payload = json.loads(RUNTIME_STATUS.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            self.add("WARN", "native permissions", str(exc))
            return
        microphone = payload.get("microphone", "unknown")
        level = "PASS" if microphone == "authorized" else "FAIL" if microphone in {"denied", "restricted"} else "WARN"
        self.add(level, "Microphone permission", str(microphone))


def main() -> None:
    parser = argparse.ArgumentParser(description="Diagnose a DS5 Vibe Controller installation")
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument("--skip-hardware", action="store_true", help="skip controller and audio checks")
    args = parser.parse_args()

    checks = Doctor(skip_hardware=args.skip_hardware).run()
    if args.json:
        print(json.dumps({"checks": [asdict(item) for item in checks]}, ensure_ascii=False, indent=2))
    else:
        for item in checks:
            print(f"{item.level:4}  {item.name:<24} {item.detail}")
        counts = {level: sum(item.level == level for item in checks) for level in ("PASS", "WARN", "FAIL")}
        print(f"\nSummary: {counts['PASS']} pass, {counts['WARN']} warn, {counts['FAIL']} fail")
    raise SystemExit(1 if any(item.level == "FAIL" for item in checks) else 0)


if __name__ == "__main__":
    main()
