# SPDX-License-Identifier: GPL-3.0-only
from struct import pack_into
from unittest import TestCase

from direwolf.gyro import MouseMotion, decode_xinput
from direwolf.profile import sample_profile


def report(yaw, pitch, trigger=0):
    data = bytearray(32)
    data[:2] = b"\x00\x14"
    pack_into("<HBB4h", data, 2, 0x1001, trigger, 42, 2048, -2048, -321, 432)
    data[14:17] = bytes((yaw & 255, pitch & 255, ((yaw >> 4) & 0xf0) | ((pitch >> 8) & 15)))
    return decode_xinput(data)


def mouse(hold=1):
    profile = sample_profile().data
    profile[137:145] = bytes((3, 12, hold, 8, 25, 25, 0, 255))
    return MouseMotion(profile)


class GyroTests(TestCase):
    def test_decodes_signed_rates_without_changing_gamepad_mapping(self):
        data = report(-577, 613, 128)
        self.assertEqual((data.yaw, data.pitch), (-577, 613))
        self.assertTrue(data.pressed(12))
        state = data.gamepad_state()
        self.assertEqual(state[3, 0], 2048)
        self.assertEqual(state[3, 1], 2047)
        self.assertEqual(state[3, 3], -321)
        self.assertEqual(state[3, 17], -1)
        self.assertEqual(state[1, 304], 1)

    def test_rear_button_flags_are_independent_of_mapped_output(self):
        data = bytearray(32)
        data[:2] = b"\x00\x14"
        pack_into("<H", data, 2, 0x1000)
        expected = decode_xinput(data).gamepad_state()
        for flags, pressed in ((0, ()), (4, (18,)), (8, (19,)), (12, (18, 19)), (0, ())):
            with self.subTest(flags=flags):
                data[19] = flags
                report = decode_xinput(data)
                self.assertEqual(tuple(key for key in (18, 19) if report.pressed(key)), pressed)
                self.assertEqual(report.gamepad_state(), expected)

    def test_hold_release_and_dead_zone(self):
        motion = mouse()
        self.assertEqual(motion.update(report(80, -80), 0), (0, 0))
        self.assertEqual(motion.update(report(80, -80), .01), (0, 0))
        self.assertEqual(motion.update(report(2, -2, 255), .02), (0, 0))
        x, y = motion.update(report(160, -160, 255), .03)
        self.assertGreater(x, 0)
        self.assertLess(y, 0)
        self.assertEqual(motion.update(report(80, -80), .04), (0, 0))

    def test_toggle_activation_and_fresh_sample_after_stall(self):
        motion = mouse(hold=0)
        motion.update(report(0, 0), 0)
        self.assertGreater(motion.update(report(100, 0, 255), .01)[0], 0)
        self.assertGreater(motion.update(report(100, 0), .02)[0], 0)
        self.assertEqual(motion.update(report(100, 0), 1), (0, 0))
        self.assertEqual(motion.update(report(100, 0, 255), 1.01), (0, 0))

    def test_motion_gain_is_stable_at_500_and_1000_hz(self):
        def sweep(rate):
            mapper = mouse()
            return sum(mapper.update(report(100, 0, 255), step/rate)[0] for step in range(rate+1))
        self.assertLessEqual(abs(sweep(500) - sweep(1000)), 1)
