from __future__ import annotations

import ctypes
import ctypes.util
import math
import threading
import time
from dataclasses import dataclass
from typing import Any


class CGPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_double), ("y", ctypes.c_double)]


K_CG_HID_EVENT_TAP = 0
K_CG_EVENT_LEFT_MOUSE_DOWN = 1
K_CG_EVENT_LEFT_MOUSE_UP = 2
K_CG_EVENT_RIGHT_MOUSE_DOWN = 3
K_CG_EVENT_RIGHT_MOUSE_UP = 4
K_CG_EVENT_MOUSE_MOVED = 5
K_CG_EVENT_LEFT_MOUSE_DRAGGED = 6
K_CG_EVENT_RIGHT_MOUSE_DRAGGED = 7
K_CG_SCROLL_EVENT_UNIT_PIXEL = 0
K_CG_MOUSE_BUTTON_LEFT = 0
K_CG_MOUSE_BUTTON_RIGHT = 1
K_CG_SCROLL_WHEEL_EVENT_IS_CONTINUOUS = 88
K_CG_SCROLL_WHEEL_EVENT_POINT_DELTA_AXIS_1 = 96
K_CG_SCROLL_WHEEL_EVENT_POINT_DELTA_AXIS_2 = 97
K_CG_SCROLL_WHEEL_EVENT_SCROLL_PHASE = 99
K_CG_SCROLL_WHEEL_EVENT_MOMENTUM_PHASE = 123

SCROLL_PHASES = {"none": 0, "began": 1, "changed": 2, "ended": 4, "cancelled": 8}
MOMENTUM_PHASES = {"none": 0, "began": 1, "changed": 2, "ended": 3}


class MacPointer:
    """Posts public CoreGraphics mouse and scroll events on macOS."""

    def __init__(self):
        self._lock = threading.RLock()
        self._cg = None
        self._cf = None
        self._held: set[str] = set()
        self._x = 0.0
        self._y = 0.0
        self._scroll_x = 0.0
        self._scroll_y = 0.0
        try:
            cg_path = ctypes.util.find_library("CoreGraphics")
            cf_path = ctypes.util.find_library("CoreFoundation")
            if cg_path and cf_path:
                self._cg = ctypes.CDLL(cg_path)
                self._cf = ctypes.CDLL(cf_path)
                self._configure_symbols()
                self._x, self._y = self._current_position()
        except OSError:
            self._cg = None
            self._cf = None

    def _configure_symbols(self) -> None:
        assert self._cg is not None and self._cf is not None
        self._cg.CGEventCreate.argtypes = [ctypes.c_void_p]
        self._cg.CGEventCreate.restype = ctypes.c_void_p
        self._cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
        self._cg.CGEventGetLocation.restype = CGPoint
        self._cg.CGEventCreateMouseEvent.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            CGPoint,
            ctypes.c_uint32,
        ]
        self._cg.CGEventCreateMouseEvent.restype = ctypes.c_void_p
        # This CoreGraphics function is variadic after wheelCount.
        self._cg.CGEventCreateScrollWheelEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32]
        self._cg.CGEventCreateScrollWheelEvent.restype = ctypes.c_void_p
        self._cg.CGEventSetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int64]
        self._cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        self._cf.CFRelease.argtypes = [ctypes.c_void_p]

    @property
    def available(self) -> bool:
        return self._cg is not None and self._cf is not None

    def _current_position(self) -> tuple[float, float]:
        if not self._cg or not self._cf:
            return 0.0, 0.0
        event = self._cg.CGEventCreate(None)
        if not event:
            return 0.0, 0.0
        try:
            point = self._cg.CGEventGetLocation(event)
            return point.x, point.y
        finally:
            self._cf.CFRelease(event)

    def _post_mouse(self, event_type: int, button: int) -> None:
        if not self._cg or not self._cf:
            raise RuntimeError("CoreGraphics mouse events are unavailable")
        event = self._cg.CGEventCreateMouseEvent(None, event_type, CGPoint(self._x, self._y), button)
        if not event:
            raise RuntimeError("failed to create mouse event")
        try:
            self._cg.CGEventPost(K_CG_HID_EVENT_TAP, event)
        finally:
            self._cf.CFRelease(event)

    def move_relative(self, dx: float, dy: float) -> None:
        if abs(dx) < 0.01 and abs(dy) < 0.01:
            return
        with self._lock:
            self._x += dx
            self._y += dy
            if "left" in self._held:
                event_type, button = K_CG_EVENT_LEFT_MOUSE_DRAGGED, K_CG_MOUSE_BUTTON_LEFT
            elif "right" in self._held:
                event_type, button = K_CG_EVENT_RIGHT_MOUSE_DRAGGED, K_CG_MOUSE_BUTTON_RIGHT
            else:
                event_type, button = K_CG_EVENT_MOUSE_MOVED, K_CG_MOUSE_BUTTON_LEFT
            self._post_mouse(event_type, button)

    def button_down(self, button: str = "left") -> None:
        with self._lock:
            if button in self._held:
                return
            if button == "right":
                self._post_mouse(K_CG_EVENT_RIGHT_MOUSE_DOWN, K_CG_MOUSE_BUTTON_RIGHT)
            else:
                self._post_mouse(K_CG_EVENT_LEFT_MOUSE_DOWN, K_CG_MOUSE_BUTTON_LEFT)
            self._held.add(button)

    def button_up(self, button: str = "left") -> None:
        with self._lock:
            if button == "right":
                self._post_mouse(K_CG_EVENT_RIGHT_MOUSE_UP, K_CG_MOUSE_BUTTON_RIGHT)
            else:
                self._post_mouse(K_CG_EVENT_LEFT_MOUSE_UP, K_CG_MOUSE_BUTTON_LEFT)
            self._held.discard(button)

    def click(self, button: str = "left") -> None:
        self.button_down(button)
        time.sleep(0.025)
        self.button_up(button)

    def scroll(
        self,
        dx: float,
        dy: float,
        phase: str = "changed",
        momentum: str = "none",
    ) -> None:
        if not self._cg or not self._cf:
            raise RuntimeError("CoreGraphics scroll events are unavailable")
        with self._lock:
            self._scroll_x += dx
            self._scroll_y += dy
            horizontal = math.trunc(self._scroll_x)
            vertical = math.trunc(self._scroll_y)
            self._scroll_x -= horizontal
            self._scroll_y -= vertical
            if horizontal == 0 and vertical == 0 and phase not in {"ended", "cancelled"} and momentum != "ended":
                return
            event = self._cg.CGEventCreateScrollWheelEvent(
                None,
                K_CG_SCROLL_EVENT_UNIT_PIXEL,
                2,
                ctypes.c_int32(vertical),
                ctypes.c_int32(horizontal),
            )
            if not event:
                raise RuntimeError("failed to create scroll event")
            try:
                self._cg.CGEventSetIntegerValueField(event, K_CG_SCROLL_WHEEL_EVENT_IS_CONTINUOUS, 1)
                self._cg.CGEventSetIntegerValueField(event, K_CG_SCROLL_WHEEL_EVENT_POINT_DELTA_AXIS_1, vertical)
                self._cg.CGEventSetIntegerValueField(event, K_CG_SCROLL_WHEEL_EVENT_POINT_DELTA_AXIS_2, horizontal)
                self._cg.CGEventSetIntegerValueField(
                    event,
                    K_CG_SCROLL_WHEEL_EVENT_SCROLL_PHASE,
                    SCROLL_PHASES.get(phase, SCROLL_PHASES["changed"]),
                )
                self._cg.CGEventSetIntegerValueField(
                    event,
                    K_CG_SCROLL_WHEEL_EVENT_MOMENTUM_PHASE,
                    MOMENTUM_PHASES.get(momentum, MOMENTUM_PHASES["none"]),
                )
                self._cg.CGEventPost(K_CG_HID_EVENT_TAP, event)
            finally:
                self._cf.CFRelease(event)

    def release_all(self) -> None:
        with self._lock:
            held = list(self._held)
        for button in held:
            try:
                self.button_up(button)
            except Exception:
                pass

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {"available": self.available, "x": round(self._x, 1), "y": round(self._y, 1), "held": sorted(self._held)}


@dataclass
class MouseCommand:
    kind: str
    dx: float = 0.0
    dy: float = 0.0
    button: str = "left"
    phase: str = "none"
    momentum: str = "none"


class TouchpadMouseInterpreter:
    """Converts DualSense contacts into pointer and Mac-like continuous scroll commands."""

    def __init__(self):
        self.reset()

    def reset(self) -> None:
        self._clear_touch()
        self._inertia_velocity = (0.0, 0.0)
        self._inertia_active = False
        self._inertia_started_at: float | None = None
        self._inertia_last_at: float | None = None
        self._momentum_started = False

    def _clear_touch(self) -> None:
        self._last_single: dict[str, Any] | None = None
        self._last_centroid: tuple[float, float] | None = None
        self._start_centroid: tuple[float, float] | None = None
        self._touch_started_at: float | None = None
        self._had_multiple = False
        self._max_distance = 0.0
        self._start_span: float | None = None
        self._max_span_change = 0.0
        self._scroll_started = False
        self._scroll_axis: str | None = None
        self._scroll_velocity = (0.0, 0.0)
        self._last_scroll_at: float | None = None

    def _stop_inertia(self) -> MouseCommand | None:
        if not self._inertia_active:
            return None
        self._inertia_active = False
        self._inertia_velocity = (0.0, 0.0)
        self._inertia_started_at = None
        self._inertia_last_at = None
        self._momentum_started = False
        return MouseCommand("scroll", phase="none", momentum="ended")

    def _update_inertia(self, now: float, config: dict[str, Any]) -> list[MouseCommand]:
        if not self._inertia_active or self._inertia_last_at is None or self._inertia_started_at is None:
            return []
        dt = max(1 / 250, min(0.05, now - self._inertia_last_at))
        self._inertia_last_at = now
        decay = float(config.get("scroll_inertia_decay", 0.88)) ** (dt * 60.0)
        vx, vy = self._inertia_velocity
        vx *= decay
        vy *= decay
        self._inertia_velocity = (vx, vy)
        elapsed = now - self._inertia_started_at
        if elapsed >= 0.65 or math.hypot(vx, vy) < 24.0:
            ending = self._stop_inertia()
            return [ending] if ending else []
        momentum = "changed" if self._momentum_started else "began"
        self._momentum_started = True
        return [MouseCommand("scroll", vx * dt, vy * dt, phase="none", momentum=momentum)]

    def update(self, touches: list[dict[str, Any]], now: float, config: dict[str, Any]) -> list[MouseCommand]:
        active = [touch for touch in touches if touch.get("active")]
        commands: list[MouseCommand] = []

        if not active:
            if self._touch_started_at is not None:
                duration_ms = (now - self._touch_started_at) * 1000
                tap_time = int(config.get("tap_max_duration_ms", 280))
                tap_distance = float(config.get("tap_max_distance", 90))
                is_tap = (
                    duration_ms <= tap_time
                    and self._max_distance <= tap_distance
                    and self._max_span_change <= tap_distance
                    and not self._scroll_started
                )
                if is_tap:
                    if self._had_multiple and config.get("two_finger_right_click", True):
                        commands.append(MouseCommand("click", button="right"))
                    elif not self._had_multiple and config.get("tap_to_click", True):
                        commands.append(MouseCommand("click", button="left"))
                elif self._had_multiple and self._scroll_started:
                    commands.append(MouseCommand("scroll", phase="ended"))
                    vx, vy = self._scroll_velocity
                    recent = self._last_scroll_at is not None and now - self._last_scroll_at <= 0.09
                    if (
                        config.get("scroll_inertia", True)
                        and recent
                        and math.hypot(vx, vy) >= 70.0
                    ):
                        speed = math.hypot(vx, vy)
                        limit = min(1800.0, speed)
                        scale = limit / speed if speed else 0.0
                        self._inertia_velocity = (vx * scale, vy * scale)
                        self._inertia_active = True
                        self._inertia_started_at = now
                        self._inertia_last_at = now
                        self._momentum_started = False
            self._clear_touch()
            if not commands:
                commands.extend(self._update_inertia(now, config))
            return commands

        interrupted = self._stop_inertia()
        if interrupted:
            commands.append(interrupted)

        centroid = (
            sum(float(touch["x"]) for touch in active) / len(active),
            sum(float(touch["y"]) for touch in active) / len(active),
        )
        if self._touch_started_at is None:
            self._touch_started_at = now
            self._start_centroid = centroid
        if self._start_centroid:
            distance = math.hypot(centroid[0] - self._start_centroid[0], centroid[1] - self._start_centroid[1])
            self._max_distance = max(self._max_distance, distance)

        if len(active) >= 2:
            entering_two_finger = not self._had_multiple
            self._had_multiple = True
            self._last_single = None
            if entering_two_finger:
                self._start_centroid = centroid
                self._max_distance = 0.0
                self._last_centroid = None
                self._last_scroll_at = now
            span = math.hypot(
                float(active[0]["x"]) - float(active[1]["x"]),
                float(active[0]["y"]) - float(active[1]["y"]),
            )
            if self._start_span is None:
                self._start_span = span
            else:
                self._max_span_change = max(self._max_span_change, abs(span - self._start_span))
            if self._last_centroid is not None:
                raw_dx = centroid[0] - self._last_centroid[0]
                raw_dy = centroid[1] - self._last_centroid[1]
                if config.get("two_finger_scroll", True) and abs(raw_dx) < 120 and abs(raw_dy) < 120:
                    deadzone = float(config.get("scroll_deadzone", 1.5))
                    raw_dx = 0.0 if abs(raw_dx) < deadzone else raw_dx
                    raw_dy = 0.0 if abs(raw_dy) < deadzone else raw_dy
                    total_dx = centroid[0] - self._start_centroid[0] if self._start_centroid else 0.0
                    total_dy = centroid[1] - self._start_centroid[1] if self._start_centroid else 0.0
                    if config.get("scroll_axis_lock", True) and self._scroll_axis is None:
                        if math.hypot(total_dx, total_dy) >= 28.0:
                            if abs(total_dx) >= abs(total_dy) * 1.35:
                                self._scroll_axis = "x"
                            elif abs(total_dy) >= abs(total_dx) * 1.35:
                                self._scroll_axis = "y"
                    if self._scroll_axis == "x":
                        raw_dy = 0.0
                    elif self._scroll_axis == "y":
                        raw_dx = 0.0
                    scale = float(config.get("scroll_sensitivity", 0.12))
                    direction = -1.0 if config.get("natural_scroll", True) else 1.0
                    dx = raw_dx * scale * direction
                    dy = raw_dy * scale * direction
                    if abs(dx) >= 0.01 or abs(dy) >= 0.01:
                        phase = "changed" if self._scroll_started else "began"
                        self._scroll_started = True
                        dt = max(1 / 250, min(0.05, now - self._last_scroll_at)) if self._last_scroll_at else 1 / 250
                        instantaneous = (dx / dt, dy / dt)
                        old_vx, old_vy = self._scroll_velocity
                        self._scroll_velocity = (
                            old_vx * 0.68 + instantaneous[0] * 0.32,
                            old_vy * 0.68 + instantaneous[1] * 0.32,
                        )
                        commands.append(MouseCommand("scroll", dx, dy, phase=phase))
            self._last_centroid = centroid
            self._last_scroll_at = now
            return commands

        self._last_centroid = None
        current = active[0]
        previous = self._last_single
        self._last_single = current
        if previous is None or previous.get("id") != current.get("id"):
            return commands
        raw_dx = float(current["x"]) - float(previous["x"])
        raw_dy = float(current["y"]) - float(previous["y"])
        if abs(raw_dx) >= 120 or abs(raw_dy) >= 120:
            return commands
        speed = math.hypot(raw_dx, raw_dy)
        sensitivity = float(config.get("sensitivity", 0.75))
        acceleration = float(config.get("acceleration", 0.015))
        gain = sensitivity * (1.0 + min(speed, 40.0) * acceleration)
        commands.append(MouseCommand("move", raw_dx * gain, raw_dy * gain))
        return commands
