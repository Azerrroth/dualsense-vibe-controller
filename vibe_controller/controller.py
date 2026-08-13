from __future__ import annotations

import threading
import time
from typing import Any

import hid

from .config import ConfigStore
from .events import EventBus
from .keyboard import MacKeyboard
from .mouse import MacPointer, TouchpadMouseInterpreter
from .stats import StatsStore


DPAD = {
    0: "up",
    1: "up_right",
    2: "right",
    3: "down_right",
    4: "down",
    5: "down_left",
    6: "left",
    7: "up_left",
    8: "neutral",
}

BUTTON_NAMES = (
    "dpad_up",
    "dpad_right",
    "dpad_down",
    "dpad_left",
    "square",
    "cross",
    "circle",
    "triangle",
    "l1",
    "r1",
    "l2",
    "r2",
    "create",
    "options",
    "l3",
    "r3",
    "ps",
    "touchpad",
    "mic",
)

TOUCHPAD_WIDTH = 1920
TOUCHPAD_HEIGHT = 1080
DUALSENSE_USB_OUTPUT_REPORT_SIZE = 63


def _hid_io_error_types() -> tuple[type[BaseException], ...]:
    """Return the I/O exceptions exposed by the installed hid binding.

    The ``hidapi`` PyPI binding raises ``OSError`` for a macOS USB unplug and
    does not expose ``HIDException``. Some alternative bindings do expose a
    custom exception, so include it only when it actually exists.
    """
    error_types: list[type[BaseException]] = [OSError]
    hid_exception = getattr(hid, "HIDException", None)
    if (
        isinstance(hid_exception, type)
        and issubclass(hid_exception, BaseException)
        and hid_exception not in error_types
    ):
        error_types.append(hid_exception)
    return tuple(error_types)


HID_IO_ERRORS = _hid_io_error_types()


def build_microphone_output_report(muted: bool) -> bytes:
    """Build the minimal Sony DualSense USB report for mic power + mute LED."""
    report = bytearray(DUALSENSE_USB_OUTPUT_REPORT_SIZE)
    report[0] = 0x02  # DS_OUTPUT_REPORT_USB
    report[2] = 0x03  # mic mute LED control + power save control
    report[9] = 0x01 if muted else 0x00
    report[10] = 0x10 if muted else 0x00  # DS_OUTPUT_POWER_SAVE_CONTROL_MIC_MUTE
    return bytes(report)


def _stick(value: int) -> float:
    normalized = (value - 127.5) / 127.5
    return round(max(-1.0, min(1.0, normalized)), 3)


def _touch_point(report: bytes | list[int], offset: int) -> dict[str, Any]:
    contact = report[offset]
    x = report[offset + 1] | ((report[offset + 2] & 0x0F) << 8)
    y = (report[offset + 2] >> 4) | (report[offset + 3] << 4)
    return {
        "active": not bool(contact & 0x80),
        "id": contact & 0x7F,
        "x": x,
        "y": y,
        "nx": round(x / (TOUCHPAD_WIDTH - 1), 4),
        "ny": round(y / (TOUCHPAD_HEIGHT - 1), 4),
    }


def parse_usb_report(report: bytes | list[int], trigger_threshold: int = 96) -> dict[str, Any]:
    if len(report) < 55 or report[0] != 0x01:
        raise ValueError("not a DualSense USB input report")

    face = report[8]
    shoulder = report[9]
    system = report[10]
    dpad = DPAD.get(face & 0x0F, "unknown")
    dpad_directions = set(dpad.split("_")) if dpad not in {"neutral", "unknown"} else set()
    buttons = {
        "dpad_up": "up" in dpad_directions,
        "dpad_right": "right" in dpad_directions,
        "dpad_down": "down" in dpad_directions,
        "dpad_left": "left" in dpad_directions,
        "square": bool(face & 0x10),
        "cross": bool(face & 0x20),
        "circle": bool(face & 0x40),
        "triangle": bool(face & 0x80),
        "l1": bool(shoulder & 0x01),
        "r1": bool(shoulder & 0x02),
        "l2": bool(shoulder & 0x04) or report[5] >= trigger_threshold,
        "r2": bool(shoulder & 0x08) or report[6] >= trigger_threshold,
        "create": bool(shoulder & 0x10),
        "options": bool(shoulder & 0x20),
        "l3": bool(shoulder & 0x40),
        "r3": bool(shoulder & 0x80),
        "ps": bool(system & 0x01),
        "touchpad": bool(system & 0x02),
        "mic": bool(system & 0x04),
    }
    battery_nibble = report[53] & 0x0F
    touches = [_touch_point(report, 33), _touch_point(report, 37)]
    return {
        "sticks": {
            "left": {"x": _stick(report[1]), "y": _stick(report[2])},
            "right": {"x": _stick(report[3]), "y": _stick(report[4])},
        },
        "triggers": {"l2": report[5], "r2": report[6]},
        "dpad": dpad,
        "buttons": buttons,
        "touchpad": {
            "width": TOUCHPAD_WIDTH,
            "height": TOUCHPAD_HEIGHT,
            "touches": touches,
            "active_count": sum(1 for touch in touches if touch["active"]),
        },
        "battery_percent": min(100, (battery_nibble + 1) * 10),
        "microphone_reported_muted": bool(report[54] & 0x04),
        "sequence": report[7],
    }


class DualSenseController:
    def __init__(
        self,
        config: ConfigStore,
        events: EventBus,
        keyboard: MacKeyboard,
        pointer: MacPointer,
        stats: StatsStore,
    ):
        self.config = config
        self.events = events
        self.keyboard = keyboard
        self.pointer = pointer
        self.stats = stats
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._state: dict[str, Any] = {
            "connected": False,
            "transport": None,
            "product": None,
            "path": None,
            "report_rate_hz": 0.0,
            "last_report_at": None,
            "sticks": {
                "left": {"x": 0.0, "y": 0.0},
                "right": {"x": 0.0, "y": 0.0},
            },
            "triggers": {"l2": 0, "r2": 0},
            "dpad": "neutral",
            "buttons": {name: False for name in BUTTON_NAMES},
            "microphone": {
                "muted": True,
                "reported_muted": None,
                "pending": False,
                "hardware_control": False,
                "reason": "startup",
                "last_write_count": None,
                "last_updated_at": None,
                "error": None,
            },
            "touchpad": {
                "width": TOUCHPAD_WIDTH,
                "height": TOUCHPAD_HEIGHT,
                "touches": [
                    {"active": False, "id": 0, "x": 0, "y": 0, "nx": 0.0, "ny": 0.0},
                    {"active": False, "id": 0, "x": 0, "y": 0, "nx": 0.0, "ny": 0.0},
                ],
                "active_count": 0,
                "mouse_action": None,
            },
            "battery_percent": None,
        }
        self._last_buttons = {name: False for name in BUTTON_NAMES}
        self._report_times: list[float] = []
        self._last_state_publish = 0.0
        self._mouse_interpreter = TouchpadMouseInterpreter()
        self._pending_mic_mute: tuple[bool, str] | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="dualsense-hid", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.keyboard.release_all()
        if self._thread:
            self._thread.join(timeout=2)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            state = dict(self._state)
            state["sticks"] = {key: dict(value) for key, value in self._state["sticks"].items()}
            state["triggers"] = dict(self._state["triggers"])
            state["buttons"] = dict(self._state["buttons"])
            state["microphone"] = dict(self._state["microphone"])
            state["touchpad"] = dict(self._state["touchpad"])
            state["touchpad"]["touches"] = [dict(touch) for touch in self._state["touchpad"]["touches"]]
            return state

    def _find_device(self) -> dict[str, Any] | None:
        cfg = self.config.get()["controller"]
        devices = hid.enumerate(int(cfg["vendor_id"]), int(cfg["product_id"]))
        if not devices:
            return None
        # hidapi bus_type: 1=USB, 2=Bluetooth. USB is mandatory for microphone V0.
        devices.sort(key=lambda item: 0 if item.get("bus_type") == 1 else 1)
        if str(cfg.get("transport", "usb")).lower() == "usb":
            return next((item for item in devices if item.get("bus_type") == 1), None)
        return devices[0]

    def _set_connection(self, connected: bool, device: dict[str, Any] | None = None) -> None:
        with self._lock:
            changed = self._state["connected"] != connected
            self._state["connected"] = connected
            if connected and device:
                path = device.get("path", b"")
                if isinstance(path, bytes):
                    path = path.decode("utf-8", errors="replace")
                self._state.update(
                    {
                        "transport": "USB" if device.get("bus_type") == 1 else "Bluetooth",
                        "product": device.get("product_string") or "DualSense",
                        "path": path,
                    }
                )
            elif not connected:
                self._state["report_rate_hz"] = 0.0
                self._state["dpad"] = "neutral"
                self._state["buttons"] = {name: False for name in BUTTON_NAMES}
                self._state["triggers"] = {"l2": 0, "r2": 0}
                self._state["microphone"].update(
                    {
                        "muted": True,
                        "reported_muted": None,
                        "pending": False,
                        "hardware_control": False,
                        "reason": "disconnected",
                        "error": None,
                    }
                )
                self._pending_mic_mute = None
                self._state["touchpad"]["active_count"] = 0
                for touch in self._state["touchpad"]["touches"]:
                    touch["active"] = False
        if changed:
            self.events.publish("connection", self.snapshot())

    def _run(self) -> None:
        while not self._stop.is_set():
            device_info = self._find_device()
            if not device_info:
                self._set_connection(False)
                self._stop.wait(1.0)
                continue
            device = hid.device()
            try:
                device.open_path(device_info["path"])
                device.set_nonblocking(0)
                self._set_connection(True, device_info)
                self._last_buttons = {name: False for name in BUTTON_NAMES}
                self._mouse_interpreter.reset()
                connect_cfg = self.config.get()["controller"].get("microphone", {})
                self.set_microphone_muted(
                    bool(connect_cfg.get("mute_on_connect", True)),
                    reason="connect",
                )
                self._flush_microphone_output(device)
                while not self._stop.is_set():
                    report = device.read(128, 250)
                    if not report:
                        continue
                    cfg = self.config.get()["controller"]
                    try:
                        parsed = parse_usb_report(report, int(cfg.get("trigger_threshold", 96)))
                    except ValueError:
                        continue
                    threshold = int(cfg.get("trigger_threshold", 96))
                    hysteresis = int(cfg.get("trigger_hysteresis", 12))
                    for trigger in ("l2", "r2"):
                        if self._last_buttons.get(trigger, False):
                            release_threshold = max(1, threshold - hysteresis)
                            parsed["buttons"][trigger] = (
                                parsed["buttons"][trigger]
                                or parsed["triggers"][trigger] >= release_threshold
                            )
                    now = time.time()
                    self._report_times.append(now)
                    cutoff = now - 2.0
                    self._report_times = [value for value in self._report_times if value >= cutoff]
                    parsed["connected"] = True
                    parsed["last_report_at"] = now
                    parsed["report_rate_hz"] = round(len(self._report_times) / 2.0, 1)
                    reported_mic_muted = parsed.pop("microphone_reported_muted", None)
                    with self._lock:
                        previous_mouse_action = self._state["touchpad"].get("mouse_action")
                        self._state.update(parsed)
                        self._state["touchpad"]["mouse_action"] = previous_mouse_action
                        self._state["microphone"]["reported_muted"] = reported_mic_muted
                    self._handle_transitions(parsed["buttons"], cfg)
                    self._flush_microphone_output(device)
                    self._handle_touchpad(parsed["touchpad"], cfg, now)
                    if now - self._last_state_publish >= 1 / 30:
                        self._last_state_publish = now
                        self.events.publish("controller", self.snapshot())
            except HID_IO_ERRORS as exc:
                self.events.publish("warning", {"source": "controller", "message": str(exc)})
            finally:
                try:
                    device.close()
                except Exception:
                    pass
                self.keyboard.release_all()
                self.pointer.release_all()
                self._mouse_interpreter.reset()
                self._set_connection(False)
                self._stop.wait(0.75)

    def set_microphone_muted(self, muted: bool | None, reason: str = "dashboard") -> dict[str, Any]:
        with self._lock:
            if not self._state["connected"]:
                raise RuntimeError("DualSense USB controller is not connected")
            current = bool(self._state["microphone"]["muted"])
            target = not current if muted is None else bool(muted)
            self._pending_mic_mute = (target, reason)
            self._state["microphone"].update(
                {
                    "muted": target,
                    "pending": True,
                    "reason": reason,
                    "last_updated_at": time.time(),
                    "error": None,
                }
            )
            state = dict(self._state["microphone"])
        self.events.publish("microphone", state)
        return state

    def _flush_microphone_output(self, device: hid.device) -> None:
        with self._lock:
            pending = self._pending_mic_mute
            self._pending_mic_mute = None
        if pending is None:
            return
        muted, reason = pending
        try:
            write_count = int(device.write(build_microphone_output_report(muted)))
            if write_count <= 0:
                raise OSError("DualSense returned an empty HID write")
        except Exception as exc:
            with self._lock:
                self._state["microphone"].update(
                    {
                        "pending": False,
                        "hardware_control": False,
                        "error": str(exc),
                    }
                )
                state = dict(self._state["microphone"])
            self.events.publish("microphone", state)
            self.events.publish("warning", {"source": "microphone", "message": str(exc)})
            return
        with self._lock:
            self._state["microphone"].update(
                {
                    "muted": muted,
                    "pending": False,
                    "hardware_control": True,
                    "reason": reason,
                    "last_write_count": write_count,
                    "last_updated_at": time.time(),
                    "error": None,
                }
            )
            state = dict(self._state["microphone"])
        self.events.publish("microphone", state)

    def _handle_transitions(self, buttons: dict[str, bool], cfg: dict[str, Any]) -> None:
        mappings = cfg.get("mappings", {})
        control_enabled = bool(cfg.get("control_enabled", False))
        microphone_cfg = cfg.get("microphone", {})
        for button, pressed in buttons.items():
            previous = self._last_buttons.get(button, False)
            if pressed == previous:
                continue
            self._last_buttons[button] = pressed
            if button == "l2" and microphone_cfg.get("l2_push_to_talk", True):
                self.set_microphone_muted(not pressed, reason="l2_press" if pressed else "l2_release")
            elif button == "mic" and pressed:
                self.set_microphone_muted(None, reason="mute_button")
            if button == "touchpad" and cfg.get("touchpad", {}).get("mode", "mouse") == "mouse":
                payload = {
                    "button": button,
                    "pressed": pressed,
                    "mapping": {"label": "Mouse Left", "behavior": "hold"},
                }
                self.events.publish("button", payload)
                if pressed:
                    self.stats.record("Mouse Click", button, {"mode": "physical"})
                    self.events.publish("stats", self.stats.snapshot())
                try:
                    if pressed and control_enabled:
                        self.pointer.button_down("left")
                    elif not pressed:
                        # Always release, even when output was disabled mid-click.
                        self.pointer.button_up("left")
                except Exception as exc:
                    self.events.publish("warning", {"source": "mouse", "message": str(exc)})
                continue
            mapping = mappings.get(button)
            payload = {"button": button, "pressed": pressed, "mapping": mapping}
            self.events.publish("button", payload)
            if not mapping:
                continue
            shortcut = str(mapping.get("shortcut", ""))
            behavior = mapping.get("behavior", "tap")
            if behavior == "disabled":
                continue
            label = str(mapping.get("label") or button)
            if pressed:
                self.stats.record(label, button, {"shortcut": shortcut, "behavior": behavior})
                self.events.publish("stats", self.stats.snapshot())
            if not control_enabled:
                continue
            try:
                if behavior == "hold":
                    if pressed:
                        self.keyboard.key_down(shortcut)
                    else:
                        self.keyboard.key_up(shortcut)
                elif pressed:
                    threading.Thread(
                        target=self.keyboard.tap,
                        args=(shortcut,),
                        name=f"shortcut-{button}",
                        daemon=True,
                    ).start()
            except Exception as exc:
                self.events.publish("warning", {"source": "keyboard", "message": str(exc)})

    def _handle_touchpad(self, touchpad: dict[str, Any], cfg: dict[str, Any], now: float) -> None:
        touch_cfg = cfg.get("touchpad", {})
        if touch_cfg.get("mode", "mouse") != "mouse":
            self._mouse_interpreter.reset()
            return
        commands = self._mouse_interpreter.update(touchpad.get("touches", []), now, touch_cfg)
        output_enabled = bool(cfg.get("control_enabled", False))
        for command in commands:
            action = {
                "kind": command.kind,
                "dx": round(command.dx, 2),
                "dy": round(command.dy, 2),
                "button": command.button,
                "phase": command.phase,
                "momentum": command.momentum,
            }
            with self._lock:
                self._state["touchpad"]["mouse_action"] = {**action, "timestamp": now}
            if command.kind == "click":
                label = "Right Click" if command.button == "right" else "Mouse Tap"
                self.stats.record(label, "touchpad", {"mode": "capacitive"})
                self.events.publish("stats", self.stats.snapshot())
                self.events.publish("pointer", action)
            elif command.kind == "scroll" and command.phase == "began":
                self.stats.record("Two-finger Scroll", "touchpad", {"mode": "continuous"})
                self.events.publish("stats", self.stats.snapshot())
                self.events.publish("pointer", action)
            elif command.kind == "scroll" and (
                abs(command.dx) >= 1
                or abs(command.dy) >= 1
                or command.phase in {"ended", "cancelled"}
                or command.momentum in {"began", "ended"}
            ):
                self.events.publish("pointer", action)
            if not output_enabled:
                continue
            try:
                if command.kind == "move":
                    self.pointer.move_relative(command.dx, command.dy)
                elif command.kind == "scroll":
                    self.pointer.scroll(command.dx, command.dy, command.phase, command.momentum)
                elif command.kind == "click":
                    threading.Thread(
                        target=self.pointer.click,
                        args=(command.button,),
                        name=f"mouse-click-{command.button}",
                        daemon=True,
                    ).start()
            except Exception as exc:
                self.events.publish("warning", {"source": "mouse", "message": str(exc)})
