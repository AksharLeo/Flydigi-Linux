# SPDX-License-Identifier: GPL-3.0-only
from collections import deque
from contextlib import nullcontext
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from direwolf.profile import Profile, sample_profile
from direwolf.protocol import (
    Controller, HardwareSettings, Identity, IncompleteProfile, change_hardware_toggle, frame, save_onboard,
)
from direwolf.usb import Device, DeviceError, Disconnected


class FakeUSB:
    """Emulates the measured FP4 reply layout plus one missing parcel per read."""

    def __init__(self):
        self.queue = deque()
        self.slots = []
        for index in range(8):
            profile = sample_profile()
            profile.title = f"Slot {index + 1}"
            self.slots.append(bytes(profile.data))
        self.active = 0
        self.cursor = 0
        self.memory = bytearray(self.slots[0])
        self.switch_target = None
        self.switch_transfer = None
        self.query = 0
        self.start = 0
        self.pending = False
        self.commit_ack = True
        self.settings = bytearray.fromhex("07 00 00 00 0f 00 01 02 11 01 00 01")
        self.history = []

    def reply(self, command, data):
        self.queue.append(b"\0" * 14 + bytes((0xA5, command)) + data)

    def read(self, _timeout):
        return self.queue.popleft() if self.queue else b""

    def write(self, packet):
        assert packet == frame(packet[1], packet[2:14])
        command = packet[1]
        self.history.append(command)
        data = packet[2:14]
        if command == 0x10:
            self.reply(command, bytes((132, 0, 0, 0, 0, 0x39, 0x72, 1, 2, 0, 6, self.cursor)))
        elif command == 0x20:
            self.reply(command, bytes((self.cursor,)))
        elif command == 0x21:
            self.cursor = data[0]
            if self.cursor < 4:
                assert self.cursor == self.active
            profile = self.memory if self.cursor == self.active else self.slots[self.cursor]
            self.query += 1
            for index in range(84):
                if index != self.query % 84:
                    self.reply(0x22, bytes((index,)) + profile[index * 10:index * 10 + 10])
            # A read during a pending write can invalidate the commit.
            self.pending = False
        elif command == 0x23:
            self.start = data[0]
            self.reply(command, b"\0")
        elif command == 0x25:
            assert data[:2] == b"\x54\xa0" and 4 <= data[2] < 8
            self.switch_target = self.cursor = data[2]
            self.switch_transfer = bytearray(840)
            self.reply(command, b"\0")
        elif command == 0x24:
            relative = data[11]
            if self.switch_transfer is not None:
                self.switch_transfer[relative * 10:relative * 10 + 10] = data[:10]
                if relative == 83:
                    self.slots[self.switch_target] = bytes(self.switch_transfer)
                    self.switch_transfer = None
            else:
                index = self.start + relative
                self.memory[index * 10:index * 10 + 10] = data[:10]
                self.pending = True
            self.reply(command, bytes((relative + 1,)) + data[:10])
        elif command == 0x50 and data[0] == 2:
            assert data[1] == self.active
            self.reply(command, b"\x02" + self.memory[225:227] + b"\x00")
        elif command == 0x50 and data[0] == 3:
            assert self.pending
            self.memory[225:227] = data[1:3]
            self.slots[self.active] = bytes(self.memory)
            if self.commit_ack:
                self.reply(command, b"\x03\x01")
        elif command == 0x50 and data[0] == 5:
            self.active = self.cursor = data[1]
            self.memory = bytearray(self.slots[self.active])
            self.reply(command, b"\x05\x01")
        elif command == 0x50 and data[0] == 7:
            self.reply(command, bytes(self.settings))
        elif command == 0x50 and data[0] in (6, 8, 9, 14, 16):
            offset = {6: 1, 8: 2, 9: 3, 14: 9, 16: 11}[data[0]]
            self.settings[offset] = data[1]
        elif command == 0xA2:
            self.settings[5] = data[0]
        else:
            raise AssertionError(f"Unexpected command {command:#x}")


class ProtocolTests(TestCase):
    def setUp(self):
        self.addCleanup(patch.stopall)
        patch("direwolf.protocol.sleep").start()
        ticks = iter(i * 0.001 for i in range(200_000))
        patch("direwolf.protocol.monotonic", side_effect=lambda: next(ticks)).start()
        self.usb = FakeUSB()
        self.controller = Controller(self.usb)

    def test_configuration_is_reassembled_and_original_slot_restored(self):
        self.assertEqual([self.controller.inspect_profile(slot) for slot in range(4)], self.usb.slots[:4])
        self.assertEqual(self.usb.active, 0)
        self.assertGreaterEqual(self.usb.query, 2)

    def test_configuration_read_waits_for_slow_receiver_parcels(self):
        read = self.usb.read
        now = 0.0

        def slow_read(timeout):
            nonlocal now
            packet = read(timeout)
            now += 0.03 if packet[15:16] == b"\x22" else 0.001
            return packet

        with patch.object(self.usb, "read", side_effect=slow_read), patch(
            "direwolf.protocol.monotonic", side_effect=lambda: now
        ):
            self.assertEqual(self.controller.inspect_profile(2), self.usb.slots[2])
        self.assertEqual(self.usb.active, 0)

    def test_switch_save_transfers_only_switch_slot_and_restores_pc_cursor(self):
        before = self.usb.slots.copy()
        loaded = self.controller.inspect_profile(7)
        self.assertEqual(loaded, before[7])
        self.assertEqual(self.controller.active_slot(), 0)
        modified = Profile(loaded)
        modified.title = "NS test"
        backup = []
        saved = self.controller.save_profile(7, loaded, bytes(modified.data), backup.append)
        self.assertEqual(saved, bytes(modified.data))
        self.assertEqual(self.usb.slots, before[:7] + [saved])
        self.assertEqual(backup, [loaded])
        self.assertEqual(self.controller.active_slot(), 0)
        self.assertEqual(self.usb.history.count(0x25), 1)
        self.assertNotIn(0x23, self.usb.history)

    def test_save_commits_acked_parcels_without_intervening_read(self):
        before = self.usb.slots[2]
        other_slots = self.usb.slots[:2] + self.usb.slots[3:]
        modified = Profile(before)
        modified.title = "Racing"
        modified.set_binding(18, 5, 0, 0)
        backup = []
        saved = self.controller.save_profile(2, before, bytes(modified.data), backup.append)
        self.assertEqual(backup, [before])
        self.assertEqual(saved, self.usb.slots[2])
        self.assertEqual(self.usb.slots[:2] + self.usb.slots[3:], other_slots)
        self.assertEqual(saved[:225] + saved[227:], modified.data[:225] + modified.data[227:])
        self.assertEqual(self.usb.active, 0)

    def test_device_toggles_round_trip_without_changing_other_settings_or_slots(self):
        device = Device("1-2", 1, 12, "Flydigi Direwolf 4")
        before = self.usb.slots.copy()
        initial = HardwareSettings(15, 1000, False, True, True, True, False, True)
        self.assertEqual(self.controller.hardware_settings(), initial)
        with patch("direwolf.protocol.USB", side_effect=lambda _: nullcontext(self.usb)):
            with patch("direwolf.protocol.discover", return_value=[device]):
                for name in ("quick_switch", "turbo_function", "joystick_debounce",
                             "automatic_calibration", "rebounce", "dock_smart_sleep"):
                    with self.subTest(name=name):
                        original = getattr(initial, name)
                        for enabled in (not original, original):
                            self.assertEqual(change_hardware_toggle(device, name, enabled), device)
                            self.assertEqual(self.controller.hardware_settings(), replace(initial, **{name: enabled}))
        self.assertEqual(self.usb.history.count(0xA2), 2)
        self.assertEqual(self.usb.active, 0)
        self.assertEqual(self.usb.slots, before)

    def test_unknown_device_toggle_cannot_be_written(self):
        device = Device("1-2", 1, 12, "Flydigi Direwolf 4")
        self.usb.settings[11] = 0xFF
        self.assertIsNone(self.controller.hardware_settings().dock_smart_sleep)
        with patch("direwolf.protocol.USB", return_value=nullcontext(self.usb)):
            with self.assertRaisesRegex(DeviceError, "did not report"):
                change_hardware_toggle(device, "dock_smart_sleep", True)
        self.assertEqual(self.usb.settings[11], 0xFF)

    def test_stale_editor_refuses_writing(self):
        stale = bytearray(self.usb.slots[1])
        stale[13] = 4
        with self.assertRaisesRegex(DeviceError, "onboard profile changed"):
            self.controller.save_profile(1, bytes(stale), bytes(stale), lambda _: self.fail())
        self.assertNotIn(0x23, self.usb.history)
        self.assertEqual(self.usb.active, 0)

    def test_incomplete_pre_save_read_restores_active_slot_without_writing(self):
        read = self.usb.read

        def drop_parcels(timeout):
            packet = read(timeout)
            return b"" if packet[15:16] == b"\x22" else packet

        before = self.usb.slots[2]
        with patch.object(self.usb, "read", side_effect=drop_parcels):
            with self.assertRaisesRegex(IncompleteProfile, "PC slot 3 returned"):
                self.controller.save_profile(2, before, before, lambda _: self.fail())
        self.assertNotIn(0x23, self.usb.history)
        self.assertEqual(self.usb.active, 0)


    def test_flash_readback_handles_a_lost_commit_ack(self):
        self.usb.commit_ack = False
        before = self.usb.slots[0]
        edited = sample_profile()
        edited.title = "Practice"
        saved = self.controller.save_profile(0, before, bytes(edited.data), lambda _: None)
        self.assertEqual(saved, self.usb.slots[0])
        self.assertEqual(saved[770:790], edited.data[770:790])

    def test_reconnect_checks_same_controller_and_does_not_repeat_flash(self):
        device = Device("1-2", 1, 12, "Flydigi Direwolf 4")
        replacement = Device("1-2", 1, 13, "Flydigi Direwolf 4")
        before = self.usb.slots[2]
        edited = sample_profile()
        edited.title = "Practice"
        original_write = self.usb.write
        saves = []

        def disconnect_after_commit(packet):
            original_write(packet)
            if packet[1:3] == b"\x50\x03":
                saves.append(packet)
                self.usb.queue.clear()
                raise Disconnected("Receiver restarted")

        self.usb.write = disconnect_after_commit
        with patch("direwolf.protocol.USB", side_effect=lambda _: nullcontext(self.usb)):
            with patch("direwolf.protocol.discover", side_effect=([device], [replacement])):
                actual, saved = save_onboard(device, 132, bytes(4), 2, before, bytes(edited.data),
                                             lambda _: None, lambda _: None)
        self.assertEqual(actual, replacement)
        self.assertEqual(saved, self.usb.slots[2])
        self.assertEqual(self.usb.active, 0)
        self.assertEqual(len(saves), 1)


    def test_battery_estimate_distinguishes_charge_and_unknown(self):
        cases = (
            (0, 0, False, "Critical (0/5 bars)"),
            (1, 20, False, "Low (1/5 bars)"),
            (2, 40, False, "2/5 bars"),
            (3, 60, False, "3/5 bars"),
            (4, 80, False, "High (4/5 bars)"),
            (5, 100, False, "Full (100%)"),
            (6, None, True, "Charging"),
            (0x10, 0, True, "Charging (0/5 bars)"),
            (0x11, 20, True, "Charging (1/5 bars)"),
            (0x12, 40, True, "Charging (2/5 bars)"),
            (0x13, 60, True, "Charging (3/5 bars)"),
            (0x14, 80, True, "Charging (4/5 bars)"),
            (0x15, 100, True, "Charging (5/5 bars)"),
            (0x24, 100, False, "Full (100%)"),
            (0x25, 100, False, "Full (100%)"),
            (0x1F, None, True, "Charging"),
            (0x31, None, False, "Unknown"),
            (0xFF, None, False, "Unknown"),
        )
        for raw, percent, charging, label in cases:
            with self.subTest(raw=raw):
                identity = Identity(132, "7.2.3.9", raw, 0, 6)
                self.assertEqual(identity.battery_percent, percent)
                self.assertEqual(identity.battery_charging, charging)
                self.assertEqual(identity.battery_full, raw in (5, 0x24, 0x25))
                self.assertEqual(identity.battery_low, raw in (0, 1))
                self.assertEqual(identity.battery_label, label)

    def test_wired_four_bars_with_charging_stopped_is_displayed_as_full(self):
        identity = Identity(132, "7.2.4.0", 0x04, 1, 6)
        self.assertTrue(identity.battery_full)
        self.assertTrue(identity.battery_likely_full)
        self.assertEqual(identity.battery_level, 4)
        self.assertEqual(identity.battery_percent, 100)
        self.assertEqual(identity.battery_label, "Full (100%)")

        charging = Identity(132, "7.2.4.0", 0x14, 1, 6)
        self.assertFalse(charging.battery_full)
        self.assertEqual(charging.battery_label, "Charging (4/5 bars)")
