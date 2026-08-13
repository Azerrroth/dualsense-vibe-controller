from __future__ import annotations

import ctypes
import ctypes.util
import threading
import time
from dataclasses import dataclass


KEY_CODES = {
    "a": 0,
    "s": 1,
    "d": 2,
    "f": 3,
    "h": 4,
    "g": 5,
    "z": 6,
    "x": 7,
    "c": 8,
    "v": 9,
    "b": 11,
    "q": 12,
    "w": 13,
    "e": 14,
    "r": 15,
    "y": 16,
    "t": 17,
    "1": 18,
    "2": 19,
    "3": 20,
    "4": 21,
    "6": 22,
    "5": 23,
    "=": 24,
    "9": 25,
    "7": 26,
    "-": 27,
    "8": 28,
    "0": 29,
    "]": 30,
    "o": 31,
    "u": 32,
    "[": 33,
    "i": 34,
    "p": 35,
    "enter": 36,
    "return": 36,
    "l": 37,
    "j": 38,
    "'": 39,
    "k": 40,
    ";": 41,
    "\\": 42,
    ",": 43,
    "/": 44,
    "n": 45,
    "m": 46,
    ".": 47,
    "tab": 48,
    "space": 49,
    "`": 50,
    "delete": 51,
    "escape": 53,
    "esc": 53,
    "fn": 63,
    "left": 123,
    "right": 124,
    "down": 125,
    "up": 126,
}

MODIFIER_CODES = {
    "cmd": 55,
    "command": 55,
    "shift": 56,
    "caps": 57,
    "option": 58,
    "alt": 58,
    "ctrl": 59,
    "control": 59,
}

MODIFIER_FLAGS = {
    55: 1 << 20,  # kCGEventFlagMaskCommand
    56: 1 << 17,  # kCGEventFlagMaskShift
    57: 1 << 16,  # kCGEventFlagMaskAlphaShift
    58: 1 << 19,  # kCGEventFlagMaskAlternate
    59: 1 << 18,  # kCGEventFlagMaskControl
}

# Give the foreground application one run-loop turn to observe the modifier
# before the primary key. This avoids Shift+Enter becoming a bare Enter in
# latency-sensitive editors and input methods.
MODIFIER_SETTLE_SECONDS = 0.030
MODIFIER_RELEASE_SECONDS = 0.015


@dataclass(frozen=True)
class Shortcut:
    modifiers: tuple[int, ...]
    key: int


def parse_shortcut(value: str) -> Shortcut:
    parts = [part.strip().lower() for part in value.split("+") if part.strip()]
    if not parts:
        raise ValueError("shortcut cannot be empty")
    key_name = parts[-1]
    if key_name not in KEY_CODES:
        raise ValueError(f"unsupported key: {key_name}")
    modifiers: list[int] = []
    for name in parts[:-1]:
        if name not in MODIFIER_CODES:
            raise ValueError(f"unsupported modifier: {name}")
        modifiers.append(MODIFIER_CODES[name])
    return Shortcut(tuple(modifiers), KEY_CODES[key_name])


class MacKeyboard:
    def __init__(self):
        self._lock = threading.Lock()
        self._held: set[str] = set()
        self._cg = None
        self._cf = None
        try:
            cg_path = ctypes.util.find_library("CoreGraphics")
            cf_path = ctypes.util.find_library("CoreFoundation")
            if cg_path and cf_path:
                self._cg = ctypes.CDLL(cg_path)
                self._cf = ctypes.CDLL(cf_path)
                self._configure_symbols()
        except OSError:
            self._cg = None
            self._cf = None

    def _configure_symbols(self) -> None:
        assert self._cg is not None and self._cf is not None
        self._cg.CGEventCreateKeyboardEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_bool]
        self._cg.CGEventCreateKeyboardEvent.restype = ctypes.c_void_p
        self._cg.CGEventPost.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
        self._cg.CGEventGetFlags.argtypes = [ctypes.c_void_p]
        self._cg.CGEventGetFlags.restype = ctypes.c_uint64
        self._cg.CGEventSetFlags.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
        self._cf.CFRelease.argtypes = [ctypes.c_void_p]
        if hasattr(self._cg, "CGPreflightPostEventAccess"):
            self._cg.CGPreflightPostEventAccess.restype = ctypes.c_bool
        if hasattr(self._cg, "CGRequestPostEventAccess"):
            self._cg.CGRequestPostEventAccess.restype = ctypes.c_bool

    @property
    def available(self) -> bool:
        return self._cg is not None

    def has_access(self) -> bool:
        if not self._cg:
            return False
        fn = getattr(self._cg, "CGPreflightPostEventAccess", None)
        return bool(fn()) if fn else True

    def request_access(self) -> bool:
        if not self._cg:
            return False
        fn = getattr(self._cg, "CGRequestPostEventAccess", None)
        return bool(fn()) if fn else self.has_access()

    def _post(self, keycode: int, is_down: bool, flags: int | None = None) -> None:
        if not self._cg or not self._cf:
            raise RuntimeError("CoreGraphics keyboard events are unavailable")
        event = self._cg.CGEventCreateKeyboardEvent(None, keycode, is_down)
        if not event:
            raise RuntimeError("failed to create keyboard event")
        try:
            if flags is not None:
                # Preserve flags synthesized by macOS itself (notably
                # kCGEventFlagMaskSecondaryFn while L2 holds Fn) and add only
                # the explicit modifiers required by this shortcut.
                native_flags = int(self._cg.CGEventGetFlags(event))
                self._cg.CGEventSetFlags(event, native_flags | flags)
            self._cg.CGEventPost(0, event)
        finally:
            self._cf.CFRelease(event)

    @staticmethod
    def _modifier_flags(shortcut: Shortcut) -> int:
        flags = 0
        for modifier in shortcut.modifiers:
            flags |= MODIFIER_FLAGS[modifier]
        return flags

    def _key_down_locked(self, value: str, shortcut: Shortcut) -> bool:
        if value in self._held:
            return False
        flags = 0
        for modifier in shortcut.modifiers:
            flags |= MODIFIER_FLAGS[modifier]
            # Let CGEventCreateKeyboardEvent describe the modifier transition.
            # Overwriting these flags breaks special modifiers such as Fn.
            self._post(modifier, True)
            time.sleep(MODIFIER_SETTLE_SECONDS)
        self._post(shortcut.key, True, flags if shortcut.modifiers else None)
        self._held.add(value)
        return True

    def _key_up_locked(self, value: str, shortcut: Shortcut) -> None:
        flags = self._modifier_flags(shortcut)
        self._post(shortcut.key, False, flags if shortcut.modifiers else None)
        if shortcut.modifiers:
            time.sleep(MODIFIER_RELEASE_SECONDS)
        for index, modifier in enumerate(reversed(shortcut.modifiers)):
            flags &= ~MODIFIER_FLAGS[modifier]
            self._post(modifier, False)
            if index + 1 < len(shortcut.modifiers):
                time.sleep(MODIFIER_RELEASE_SECONDS)
        self._held.discard(value)

    def key_down(self, value: str) -> None:
        shortcut = parse_shortcut(value)
        with self._lock:
            self._key_down_locked(value, shortcut)

    def key_up(self, value: str) -> None:
        shortcut = parse_shortcut(value)
        with self._lock:
            self._key_up_locked(value, shortcut)

    def tap(self, value: str, duration: float = 0.035) -> None:
        shortcut = parse_shortcut(value)
        # Serialize the complete chord so two controller actions cannot
        # interleave their modifier/key press and release sequences.
        with self._lock:
            if not self._key_down_locked(value, shortcut):
                return
            time.sleep(duration)
            self._key_up_locked(value, shortcut)

    def release_all(self) -> None:
        with self._lock:
            values = list(self._held)
        for value in values:
            try:
                self.key_up(value)
            except Exception:
                pass
