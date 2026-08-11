from __future__ import annotations

import copy
import threading
from pathlib import Path
from typing import Any

import yaml


DEFAULT_CONFIG: dict[str, Any] = {
    "controller": {
        "vendor_id": 0x054C,
        "product_id": 0x0CE6,
        "transport": "usb",
        "trigger_threshold": 96,
        "trigger_hysteresis": 12,
        "control_enabled": False,
        "microphone": {
            "mute_on_connect": True,
            "l2_push_to_talk": True,
        },
        "touchpad": {
            "mode": "mouse",
            "sensitivity": 0.75,
            "acceleration": 0.015,
            "scroll_sensitivity": 0.12,
            "scroll_deadzone": 1.5,
            "two_finger_scroll": True,
            "scroll_axis_lock": True,
            "scroll_inertia": True,
            "scroll_inertia_decay": 0.88,
            "natural_scroll": True,
            "tap_to_click": True,
            "two_finger_right_click": True,
            "tap_max_duration_ms": 280,
            "tap_max_distance": 90,
        },
        "mappings": {},
    },
    "audio": {
        "device_name": "DualSense Wireless Controller",
        "sample_rate": 16000,
        "channels": 1,
    },
    "codex": {
        "command": "codex",
        "cwd": str(Path.cwd()),
        "sandbox": "read-only",
    },
}


def _deep_merge(base: dict[str, Any], overlay: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_CONFIG)
        self.reload()

    def reload(self) -> dict[str, Any]:
        with self._lock:
            loaded: dict[str, Any] = {}
            if self.path.exists():
                raw = yaml.safe_load(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    loaded = raw
            self._data = _deep_merge(DEFAULT_CONFIG, loaded)
            self._validate(self._data)
            return copy.deepcopy(self._data)

    def get(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def update(self, data: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            candidate = _deep_merge(self._data, data)
            self._validate(candidate)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                yaml.safe_dump(candidate, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            self._data = candidate
            return copy.deepcopy(candidate)

    @staticmethod
    def _validate(data: dict[str, Any]) -> None:
        controller = data.get("controller", {})
        threshold = int(controller.get("trigger_threshold", 96))
        if not 1 <= threshold <= 254:
            raise ValueError("trigger_threshold must be between 1 and 254")
        hysteresis = int(controller.get("trigger_hysteresis", 12))
        if not 0 <= hysteresis <= 64:
            raise ValueError("trigger_hysteresis must be between 0 and 64")

        microphone = controller.get("microphone", {})
        for key in ("mute_on_connect", "l2_push_to_talk"):
            if not isinstance(microphone.get(key, True), bool):
                raise ValueError(f"controller.microphone.{key} must be a boolean")

        touchpad = controller.get("touchpad", {})
        if touchpad.get("mode", "mouse") not in {"mouse", "off"}:
            raise ValueError("touchpad.mode must be mouse or off")
        if not 0.1 <= float(touchpad.get("sensitivity", 0.75)) <= 4.0:
            raise ValueError("touchpad.sensitivity must be between 0.1 and 4.0")
        if not 0.0 <= float(touchpad.get("acceleration", 0.015)) <= 0.1:
            raise ValueError("touchpad.acceleration must be between 0 and 0.1")
        if not 0.01 <= float(touchpad.get("scroll_sensitivity", 0.12)) <= 2.0:
            raise ValueError("touchpad.scroll_sensitivity must be between 0.01 and 2.0")
        if not 0.0 <= float(touchpad.get("scroll_deadzone", 1.5)) <= 20.0:
            raise ValueError("touchpad.scroll_deadzone must be between 0 and 20")
        if not 0.5 <= float(touchpad.get("scroll_inertia_decay", 0.88)) <= 0.99:
            raise ValueError("touchpad.scroll_inertia_decay must be between 0.5 and 0.99")
        for key in ("two_finger_scroll", "scroll_axis_lock", "scroll_inertia", "natural_scroll"):
            if not isinstance(touchpad.get(key, True), bool):
                raise ValueError(f"controller.touchpad.{key} must be a boolean")
        if not 80 <= int(touchpad.get("tap_max_duration_ms", 280)) <= 1000:
            raise ValueError("touchpad.tap_max_duration_ms must be between 80 and 1000")
        if not 10 <= int(touchpad.get("tap_max_distance", 90)) <= 500:
            raise ValueError("touchpad.tap_max_distance must be between 10 and 500")

        mappings = controller.get("mappings", {})
        if not isinstance(mappings, dict):
            raise ValueError("controller.mappings must be an object")
        for button, mapping in mappings.items():
            if not isinstance(mapping, dict):
                raise ValueError(f"mapping for {button} must be an object")
            if mapping.get("behavior") not in {"tap", "hold", "disabled"}:
                raise ValueError(f"mapping behavior for {button} must be tap, hold, or disabled")
            if not str(mapping.get("shortcut", "")).strip():
                raise ValueError(f"mapping shortcut for {button} cannot be empty")

        audio = data.get("audio", {})
        if int(audio.get("sample_rate", 16000)) not in {16000, 24000, 44100, 48000}:
            raise ValueError("unsupported audio sample rate")
        if int(audio.get("channels", 1)) not in {1, 2}:
            raise ValueError("audio channels must be 1 or 2")

        codex = data.get("codex", {})
        if codex.get("sandbox") not in {"read-only", "workspace-write"}:
            raise ValueError("Codex sandbox must be read-only or workspace-write")
