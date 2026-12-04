# SPDX-License-Identifier: GPL-3.0-only
import unittest

from direwolf.profile import Action, Macro, Profile, rescale_trigger_window, sample_profile
from direwolf.usb import DeviceError


class ProfileTests(unittest.TestCase):
    def test_title_preserves_unknown_bytes(self):
        profile = sample_profile()
        before = bytes(profile.data)
        profile.title = "Shooter 🐺"
        self.assertEqual(profile.title, "Shooter 🐺")
        self.assertEqual(profile.data[:770], before[:770])
        self.assertEqual(profile.data[790:], before[790:])
        with self.assertRaises(ValueError):
            profile.title = "🐺" * 6

    def test_turbo_resolves_default_to_a_real_button(self):
        profile = sample_profile()
        profile.set_binding(4, 255, 2, 12)
        self.assertEqual(profile.binding(4), (4, 2, 12))
        with self.assertRaises(ValueError):
            profile.set_binding(18, 255, 1, 12)

    def test_turbo_accepts_every_integer_rate(self):
        profile = sample_profile()
        for rate in range(1, 31):
            with self.subTest(rate=rate):
                profile.set_binding(18, 4, 1, rate)
                self.assertEqual(Profile(profile.data).binding(18), (4, 1, rate))
        for rate in (0, 31):
            with self.assertRaises(ValueError):
                profile.set_binding(18, 4, 1, rate)

    def test_stick_curve_compiles_the_playback_bank(self):
        profile = sample_profile()
        profile.set_stick(0, 3, 10, 63, 63, 127, 127, 20, 1)
        self.assertLess(profile.data[791], 50)
        self.assertEqual(profile.data[799:802], bytes((150, 1, 20)))
        self.assertEqual(profile.data[802:814], sample_profile().data[802:814])

    def test_shape_change_preserves_both_existing_curve_representations(self):
        profile = sample_profile()
        profile.data[115] = 120
        profile.data[792] = 61
        before = bytearray(profile.data)
        profile.set_stick(0, 0, 0, 64, 64, 127, 127, 0, 0)
        before[800] = 0
        self.assertEqual(profile.data, before)

    def test_macro_round_trip_and_removal_preserve_other_macro(self):
        profile = sample_profile()
        first = Macro(18, 2, (Action(0, 4, 1), Action(50, 4, 0)), 80)
        second = Macro(19, 3, (Action(0, 161, 2), Action(90, 160, 2)), 250)
        profile.replace_macro(18, first)
        profile.replace_macro(19, second)
        reread = Profile(profile.data)
        self.assertEqual(reread.macros(), [first, second])
        self.assertEqual(reread.binding(18), (32, 0, 0))
        with self.assertRaises(DeviceError):
            reread.set_binding(18, 4, 0, 0)
        reread.replace_macro(18, None)
        self.assertEqual(reread.macros(), [second])
        self.assertEqual(reread.binding(18), (255, 0, 0))
        self.assertEqual(reread.binding(19), (32, 0, 0))

    def test_restore_defaults_resets_settings_but_preserves_profile_identity(self):
        profile = sample_profile()
        profile.title = "My profile"
        profile.data[225:227] = b"\x12\x34"
        profile.data[814:820] = b"custom"
        profile.replace_macro(18, Macro(18, 1, (Action(0, 4, 1), Action(40, 4, 0))))
        profile.data[137] = 3
        profile.restore_defaults(132)

        self.assertEqual(profile.title, "My profile")
        self.assertEqual(profile.data[225:227], b"\x12\x34")
        self.assertEqual(profile.data[814:820], b"custom")
        self.assertEqual(profile.binding(18), (255, 0, 0))
        self.assertEqual(profile.macros(), [])
        self.assertEqual(profile.data[109:116], bytes((0, 0, 63, 63, 127, 127, 127)))
        self.assertEqual(profile.data[137:145], bytes((0, 12, 0, 8, 25, 25, 0, 0)))
        self.assertEqual(profile.data[149], 50)
        defaults = bytes(profile.data)
        profile.restore_defaults(148)
        self.assertEqual(profile.data, defaults)
        with self.assertRaises(DeviceError):
            profile.restore_defaults(151)
        self.assertEqual(profile.data, defaults)

    def test_trigger_range_moves_points_and_keeps_outputs(self):
        self.assertEqual(rescale_trigger_window((0, 0, 0, 255, 255, 255), 32, 230),
                         (32, 32, 0, 230, 255, 230))
        self.assertEqual(rescale_trigger_window((0, 64, 128, 192, 200, 255), 25, 225),
                         (25, 75, 128, 176, 200, 225))
        with self.assertRaises(ValueError):
            rescale_trigger_window((0, 0, 0, 255, 255, 255), 64, 64)

    def test_invalid_macro_changes_no_bytes(self):
        profile = sample_profile()
        before = bytes(profile.data)
        with self.assertRaises(ValueError):
            profile.replace_macro(18, Macro(18, 1, (Action(11, 4, 1),)))
        self.assertEqual(profile.data, before)


if __name__ == "__main__":
    unittest.main()
