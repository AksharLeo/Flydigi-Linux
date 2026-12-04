# SPDX-License-Identifier: GPL-3.0-only
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from direwolf.input import BluetoothPad, EVENT, SWITCH_KEYS, Joystick, SwitchMotion, discover_bluetooth_pads, xbox_button_names


class SwitchInputTests(TestCase):
    def test_legacy_xbox_labels_use_face_and_shoulder_codes_even_without_home(self):
        capabilities = bytearray(96)
        for code in range(304, 314):
            capabilities[code // 8] |= 1 << (code % 8)
        self.assertEqual([xbox_button_names(capabilities)[code] for code in (308, 309, 310, 311)],
                         ["LB", "RB", "View", "Menu"])
        capabilities[314 // 8] |= 1 << (314 % 8)
        self.assertEqual(xbox_button_names(capabilities)[314], "View")

    def test_stick_monitor_uses_integer_center_without_masking_an_offset(self):
        joystick = Joystick.__new__(Joystick)
        joystick.axes = {0: (0, 65535), 1: (-32768, 32767), 3: (-32767, 32767), 2: (0, 1023)}
        self.assertEqual(joystick.axis_value(0, 32767), 0.5)
        self.assertEqual(joystick.axis_value(1, 0), 0.5)
        self.assertEqual(joystick.axis_value(3, 0), 0.5)
        self.assertLess(joystick.axis_value(0, 32512), 0.5)
        self.assertEqual(joystick.axis_value(1, -32768), 0)
        self.assertEqual(joystick.axis_value(1, 32767), 1)
        self.assertEqual(joystick.axis_value(2, 0), 0)

    def test_switch_buttons_match_the_controller_diagram_positions(self):
        self.assertEqual([SWITCH_KEYS[code] for code in (308, 307, 310, 311, 314, 315, 312, 313)],
                         ["X", "Y", "LB", "RB", "View", "Menu", "LT", "RT"])

    def test_motion_node_is_matched_to_its_own_bluetooth_gamepad(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)

            def add_event(number, controller, properties, bus="0005", vendor="057e", product="2009", axes="3f"):
                device = root / f"event{number}" / "device"
                (device / "id").mkdir(parents=True)
                (device / "capabilities").mkdir()
                parent = root / controller
                parent.mkdir(exist_ok=True)
                (device / "device").symlink_to(parent, target_is_directory=True)
                (device / "capabilities" / "abs").write_text(axes)
                (device / "properties").write_text(properties)
                for field, value in (("bustype", bus), ("vendor", vendor), ("product", product)):
                    (device / "id" / field).write_text(value)

            add_event(0, "first", "0")
            add_event(1, "second", "40")
            add_event(2, "second", "0")
            add_event(3, "wired", "0", bus="0003")
            add_event(4, "xbox", "0", vendor="045e", product="02e0")
            add_event(5, "xbox", "0", vendor="045e", product="02e0", axes="0")

            self.assertEqual(discover_bluetooth_pads(root), [
                BluetoothPad(Path("/dev/input/event0"), "switch"),
                BluetoothPad(Path("/dev/input/event2"), "switch", Path("/dev/input/event1")),
                BluetoothPad(Path("/dev/input/event4"), "xbox"),
            ])

    def test_motion_reports_preserve_signed_axes(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "motion"
            values = (-250, 40, 4096, 720, -180, 51)
            path.write_bytes(b"".join(EVENT.pack(0, 0, 3, axis, value)
                                     for axis, value in enumerate(values))
                             + EVENT.pack(0, 0, 4, 5, 12345))
            with patch("direwolf.input.axis_info", return_value=(0, -32767, 32767, 0, 0, 4096)):
                motion = SwitchMotion(path)
            try:
                self.assertEqual(motion.sample(), values)
            finally:
                motion.close()

    def test_readout_hides_resting_jitter_and_shows_rotation(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "motion"
            path.touch()
            resolution = [4096] * 3 + [14247] * 3
            with patch("direwolf.input.axis_info", side_effect=lambda _, code: (
                0, -32767, 32767, 0, 0, resolution[code]
            )):
                motion = SwitchMotion(path)
            try:
                with patch.object(motion, "sample", side_effect=[
                    (10, -8, 4090, 3000, -4000, 5000),
                    (-12, 11, 4102, -3000, 3000, -5000),
                    (-12, 11, 4102, -3000, 3000, -5000),
                    (0, 0, 4096, 284940, 0, 0),
                ]):
                    resting = "Gyro (°/s)    0.0   0.0   0.0\nAccelerometer (g)    0.00   0.00   1.00"
                    self.assertEqual(motion.readout(0), resting)
                    self.assertIsNone(motion.readout(.05))
                    self.assertEqual(motion.readout(.1), resting)
                    self.assertIn("Gyro (°/s)    10.0", motion.readout(.2))
            finally:
                motion.close()
