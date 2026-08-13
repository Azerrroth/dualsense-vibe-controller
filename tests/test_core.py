from __future__ import annotations

import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from vibe_controller.config import ConfigStore
from vibe_controller.controller import (
    HID_IO_ERRORS,
    DualSenseController,
    build_microphone_output_report,
    parse_usb_report,
)
from vibe_controller.events import EventBus
from vibe_controller.keyboard import (
    MODIFIER_RELEASE_SECONDS,
    MODIFIER_SETTLE_SECONDS,
    MacKeyboard,
    parse_shortcut,
)
from vibe_controller.mouse import TouchpadMouseInterpreter


def neutral_report() -> bytearray:
    report = bytearray(64)
    report[0] = 0x01
    report[1:5] = bytes([127, 127, 127, 127])
    report[8] = 0x08
    report[33] = 0x80
    report[37] = 0x80
    report[53] = 0x08
    return report


class ControllerReportTests(unittest.TestCase):
    def test_neutral_usb_report(self) -> None:
        state = parse_usb_report(neutral_report())
        self.assertEqual(state["dpad"], "neutral")
        self.assertFalse(any(state["buttons"].values()))
        self.assertEqual(state["triggers"], {"l2": 0, "r2": 0})
        self.assertEqual(state["battery_percent"], 90)
        self.assertFalse(state["microphone_reported_muted"])

    def test_hardware_mic_status_does_not_change_battery(self) -> None:
        report = neutral_report()
        report[54] |= 0x04
        state = parse_usb_report(report)
        self.assertEqual(state["battery_percent"], 90)
        self.assertTrue(state["microphone_reported_muted"])

    def test_face_buttons_and_trigger_threshold(self) -> None:
        report = neutral_report()
        report[8] |= 0x20 | 0x40
        report[6] = 110
        state = parse_usb_report(report, trigger_threshold=96)
        self.assertTrue(state["buttons"]["cross"])
        self.assertTrue(state["buttons"]["circle"])
        self.assertTrue(state["buttons"]["r2"])
        self.assertFalse(state["buttons"]["l2"])

    def test_dpad_cardinal_and_diagonal_buttons(self) -> None:
        report = neutral_report()
        report[8] = (report[8] & 0xF0) | 0x02
        right = parse_usb_report(report)
        self.assertEqual(right["dpad"], "right")
        self.assertTrue(right["buttons"]["dpad_right"])
        self.assertFalse(right["buttons"]["dpad_up"])

        report[8] = (report[8] & 0xF0) | 0x07
        up_left = parse_usb_report(report)
        self.assertEqual(up_left["dpad"], "up_left")
        self.assertTrue(up_left["buttons"]["dpad_up"])
        self.assertTrue(up_left["buttons"]["dpad_left"])
        self.assertFalse(up_left["buttons"]["dpad_right"])

    def test_rejects_bluetooth_report(self) -> None:
        report = neutral_report()
        report[0] = 0x31
        with self.assertRaises(ValueError):
            parse_usb_report(report)

    def test_touchpad_coordinates(self) -> None:
        report = neutral_report()
        x, y = 1000, 500
        report[33] = 0x05
        report[34] = x & 0xFF
        report[35] = ((y & 0x0F) << 4) | ((x >> 8) & 0x0F)
        report[36] = (y >> 4) & 0xFF
        touch = parse_usb_report(report)["touchpad"]
        self.assertEqual(touch["active_count"], 1)
        self.assertEqual(touch["touches"][0]["id"], 5)
        self.assertEqual((touch["touches"][0]["x"], touch["touches"][0]["y"]), (x, y))


class ControllerHotplugTests(unittest.TestCase):
    class ImmediateStop:
        def __init__(self) -> None:
            self.stopped = False

        def is_set(self) -> bool:
            return self.stopped

        def set(self) -> None:
            self.stopped = True

        def wait(self, _timeout: float) -> bool:
            return self.stopped

    class NoopOutput:
        def release_all(self) -> None:
            pass

    class FakeDevice:
        def __init__(self, read) -> None:
            self.read_result = read
            self.opened = False
            self.closed = False

        def open_path(self, _path: bytes) -> None:
            self.opened = True

        def set_nonblocking(self, _value: int) -> None:
            pass

        def write(self, report: bytes) -> int:
            return len(report)

        def read(self, _size: int, _timeout: int):
            if isinstance(self.read_result, BaseException):
                raise self.read_result
            return self.read_result()

        def close(self) -> None:
            self.closed = True

    def test_oserror_from_usb_unplug_is_a_supported_hid_error(self) -> None:
        self.assertTrue(any(issubclass(OSError, error_type) for error_type in HID_IO_ERRORS))

    def test_usb_read_error_reopens_device_instead_of_killing_worker(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            events = EventBus()
            output = self.NoopOutput()
            controller = DualSenseController(
                ConfigStore(Path(directory) / "config.yaml"),
                events,
                output,
                output,
                object(),
            )
            stop = self.ImmediateStop()
            controller._stop = stop
            device_info = {
                "path": b"fake-usb-path",
                "bus_type": 1,
                "product_string": "DualSense Wireless Controller",
            }
            controller._find_device = lambda: device_info
            unplugged = self.FakeDevice(OSError("read error"))

            def stop_after_reconnect():
                stop.set()
                return []

            reconnected = self.FakeDevice(stop_after_reconnect)
            with patch("vibe_controller.controller.hid.device", side_effect=[unplugged, reconnected]) as factory:
                controller._run()

            self.assertEqual(factory.call_count, 2)
            self.assertTrue(unplugged.closed)
            self.assertTrue(reconnected.opened)
            warnings = [event for event in events.history() if event["type"] == "warning"]
            self.assertEqual(warnings[-1]["payload"]["message"], "read error")


class TouchpadMouseTests(unittest.TestCase):
    config = {
        "sensitivity": 1.0,
        "acceleration": 0.0,
        "scroll_sensitivity": 0.5,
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
    }

    @staticmethod
    def touch(identifier: int, x: int, y: int) -> dict:
        return {"active": True, "id": identifier, "x": x, "y": y}

    def test_single_finger_moves_relative_pointer(self) -> None:
        interpreter = TouchpadMouseInterpreter()
        self.assertEqual(interpreter.update([self.touch(1, 500, 500)], 0.0, self.config), [])
        commands = interpreter.update([self.touch(1, 515, 492)], 0.02, self.config)
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0].kind, "move")
        self.assertEqual((commands[0].dx, commands[0].dy), (15.0, -8.0))

    def test_single_finger_tap_clicks_left(self) -> None:
        interpreter = TouchpadMouseInterpreter()
        interpreter.update([self.touch(2, 600, 400)], 1.0, self.config)
        commands = interpreter.update([], 1.15, self.config)
        self.assertEqual([(command.kind, command.button) for command in commands], [("click", "left")])

    def test_two_finger_scroll_and_right_click(self) -> None:
        interpreter = TouchpadMouseInterpreter()
        pair = [self.touch(1, 300, 300), self.touch(2, 700, 300)]
        interpreter.update(pair, 2.0, self.config)
        moved = [self.touch(1, 310, 320), self.touch(2, 710, 320)]
        commands = interpreter.update(moved, 2.05, self.config)
        self.assertEqual(commands[0].kind, "scroll")
        self.assertEqual(commands[0].phase, "began")
        self.assertEqual((commands[0].dx, commands[0].dy), (-5.0, -10.0))

        interpreter = TouchpadMouseInterpreter()
        interpreter.update(pair, 3.0, self.config)
        commands = interpreter.update([], 3.12, self.config)
        self.assertEqual([(command.kind, command.button) for command in commands], [("click", "right")])

    def test_two_finger_axis_lock_and_momentum(self) -> None:
        interpreter = TouchpadMouseInterpreter()
        pair = [self.touch(1, 300, 300), self.touch(2, 700, 300)]
        interpreter.update(pair, 4.0, self.config)
        moved = [self.touch(1, 304, 345), self.touch(2, 704, 345)]
        began = interpreter.update(moved, 4.02, self.config)
        self.assertEqual((began[0].phase, began[0].dx), ("began", 0.0))
        moved_again = [self.touch(1, 306, 385), self.touch(2, 706, 385)]
        changed = interpreter.update(moved_again, 4.04, self.config)
        self.assertEqual(changed[0].phase, "changed")
        ended = interpreter.update([], 4.05, self.config)
        self.assertEqual(ended[0].phase, "ended")
        momentum = interpreter.update([], 4.07, self.config)
        self.assertEqual(momentum[0].momentum, "began")
        self.assertLess(momentum[0].dy, 0)


class ConfigTests(unittest.TestCase):
    def test_partial_update_preserves_other_sections(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.yaml"
            store = ConfigStore(path)
            updated = store.update({"controller": {"trigger_threshold": 120}})
            self.assertEqual(updated["controller"]["trigger_threshold"], 120)
            self.assertEqual(updated["audio"]["sample_rate"], 16000)

    def test_invalid_trigger_threshold_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            store = ConfigStore(Path(directory) / "config.yaml")
            with self.assertRaises(ValueError):
                store.update({"controller": {"trigger_threshold": 255}})


class KeyboardTests(unittest.TestCase):
    def test_shortcut_parser(self) -> None:
        shortcut = parse_shortcut("cmd+shift+p")
        self.assertEqual(len(shortcut.modifiers), 2)
        self.assertEqual(shortcut.key, 35)

    def test_fn_shortcut(self) -> None:
        self.assertEqual(parse_shortcut("fn").key, 63)

    def test_newline_shortcut(self) -> None:
        shortcut = parse_shortcut("shift+enter")
        self.assertEqual(shortcut.modifiers, (56,))
        self.assertEqual(shortcut.key, 36)

    def test_shift_enter_posts_modifier_before_key_with_settle_delay(self) -> None:
        keyboard = MacKeyboard.__new__(MacKeyboard)
        keyboard._lock = threading.Lock()
        keyboard._held = set()
        posted = []
        keyboard._post = lambda keycode, is_down, flags=None: posted.append((keycode, is_down, flags))

        with patch("vibe_controller.keyboard.time.sleep") as sleep:
            keyboard.tap("shift+enter")

        shift = 1 << 17
        self.assertEqual(
            posted,
            [
                (56, True, None),
                (36, True, shift),
                (36, False, shift),
                (56, False, None),
            ],
        )
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            [MODIFIER_SETTLE_SECONDS, 0.035, MODIFIER_RELEASE_SECONDS],
        )

    def test_command_z_carries_command_flag_for_the_complete_key_press(self) -> None:
        keyboard = MacKeyboard.__new__(MacKeyboard)
        keyboard._lock = threading.Lock()
        keyboard._held = set()
        posted = []
        keyboard._post = lambda keycode, is_down, flags=None: posted.append((keycode, is_down, flags))

        with patch("vibe_controller.keyboard.time.sleep"):
            keyboard.tap("cmd+z")

        command = 1 << 20
        self.assertEqual(
            posted,
            [
                (55, True, None),
                (6, True, command),
                (6, False, command),
                (55, False, None),
            ],
        )

    def test_fn_hold_does_not_overwrite_native_event_flags(self) -> None:
        keyboard = MacKeyboard.__new__(MacKeyboard)
        keyboard._lock = threading.Lock()
        keyboard._held = set()
        posted = []
        keyboard._post = lambda keycode, is_down, flags=None: posted.append((keycode, is_down, flags))

        keyboard.key_down("fn")
        keyboard.key_up("fn")

        self.assertEqual(posted, [(63, True, None), (63, False, None)])

    def test_command_shift_chord_releases_key_then_modifiers_in_reverse(self) -> None:
        keyboard = MacKeyboard.__new__(MacKeyboard)
        keyboard._lock = threading.Lock()
        keyboard._held = set()
        posted = []
        keyboard._post = lambda keycode, is_down, flags=None: posted.append((keycode, is_down, flags))

        with patch("vibe_controller.keyboard.time.sleep"):
            keyboard.tap("cmd+shift+p")

        command = 1 << 20
        shift = 1 << 17
        both = command | shift
        self.assertEqual(
            posted,
            [
                (55, True, None),
                (56, True, None),
                (35, True, both),
                (35, False, both),
                (56, False, None),
                (55, False, None),
            ],
        )


class MicrophoneOutputTests(unittest.TestCase):
    def test_usb_mute_report_controls_power_and_orange_led(self) -> None:
        muted = build_microphone_output_report(True)
        self.assertEqual(len(muted), 63)
        self.assertEqual(muted[0], 0x02)
        self.assertEqual(muted[2], 0x03)
        self.assertEqual(muted[9], 0x01)
        self.assertEqual(muted[10], 0x10)

        live = build_microphone_output_report(False)
        self.assertEqual(live[2], 0x03)
        self.assertEqual(live[9], 0x00)
        self.assertEqual(live[10], 0x00)

    def test_l2_ptt_and_mic_button_update_hardware_target(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            controller = DualSenseController(
                ConfigStore(Path(directory) / "config.yaml"),
                EventBus(),
                object(),
                object(),
                object(),
            )
            controller._state["connected"] = True
            cfg = {
                "control_enabled": False,
                "mappings": {},
                "microphone": {"l2_push_to_talk": True},
                "touchpad": {"mode": "off"},
            }
            controller._handle_transitions({"l2": True}, cfg)
            self.assertFalse(controller.snapshot()["microphone"]["muted"])
            controller._handle_transitions({"l2": False}, cfg)
            self.assertTrue(controller.snapshot()["microphone"]["muted"])
            controller._handle_transitions({"mic": True}, cfg)
            self.assertFalse(controller.snapshot()["microphone"]["muted"])


if __name__ == "__main__":
    unittest.main()
