# SPDX-License-Identifier: GPL-3.0-only
from collections import deque
from contextlib import nullcontext
from unittest import TestCase
from unittest.mock import patch

from direwolf.profile import sample_profile
from direwolf.protocol import Controller, Identity, frame, save_onboard
from direwolf.usb import Device, DeviceError, Disconnected


class FakeUSB:
    """Emulates the measured FP4 reply layout plus one missing parcel per read."""

    def __init__(self):
        self.queue = deque()
        self.slots = [bytes(sample_profile().data) for _ in range(4)]
        self.active = 0
        self.memory = bytearray(self.slots[0])
        self.query = 0
        self.start = 0
        self.pending = False
        self.commit_ack = True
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
            self.reply(command, bytes((132, 0, 0, 0, 0, 0x39, 0x72, 1, 2, 0, 6, self.active)))
        elif command == 0x20:
            self.reply(command, bytes((self.active,)))
        elif command == 0x21:
            assert data[0] == self.active
            self.query += 1
            for index in range(84):
                if index != self.query % 84:
                    self.reply(0x22, bytes((index,)) + self.memory[index * 10:index * 10 + 10])
            # A read during a pending write can invalidate the commit.
            self.pending = False
        elif command == 0x23:
            self.start = data[0]
            self.reply(command, b"\0")
        elif command == 0x24:
            relative = data[11]
            index = self.start + relative
            self.memory[index * 10:index * 10 + 10] = data[:10]
            self.pending = True
            self.reply(command, bytes((relative + 1,)) + data[:10])
        elif command == 0x50 and data[0] == 2:
            self.reply(command, b"\x02" + self.memory[225:227] + data[1:2])
        elif command == 0x50 and data[0] == 3:
            assert self.pending
            self.memory[225:227] = data[1:3]
            self.slots[self.active] = bytes(self.memory)
            if self.commit_ack:
                self.reply(command, b"\x03\x01")
        elif command == 0x50 and data[0] == 5:
            self.active = data[1]
            self.memory = bytearray(self.slots[self.active])
            self.reply(command, b"\x05\x01")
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
        self.assertEqual(self.controller.inspect_profile(2), self.usb.slots[2])
        self.assertEqual(self.usb.active, 0)
        self.assertGreaterEqual(self.usb.query, 2)

    def test_save_commits_acked_parcels_without_intervening_read(self):
        before = self.usb.slots[2]
        modified = sample_profile()
        modified.title = "Racing"
        modified.set_binding(18, 5, 0, 0)
        backup = []
        saved = self.controller.save_profile(2, before, bytes(modified.data), backup.append)
        self.assertEqual(backup, [before])
        self.assertEqual(saved, self.usb.slots[2])
        self.assertEqual(saved[:225] + saved[227:], modified.data[:225] + modified.data[227:])
        self.assertEqual(self.usb.active, 0)

    def test_stale_editor_refuses_writing(self):
        stale = bytearray(self.usb.slots[1])
        stale[13] = 4
        with self.assertRaisesRegex(DeviceError, "onboard profile changed"):
            self.controller.save_profile(1, bytes(stale), bytes(stale), lambda _: self.fail())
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
            (0, 0, False, "≈0%"),
            (3, 60, False, "≈60%"),
            (4, 80, False, "High (4/5 bars)"),
            (5, 100, False, "Full (100%)"),
            (6, None, True, "Charging"),
            (0x12, 40, True, "Charging (≈40%)"),
            (0x14, 80, True, "Charging (4/5 bars)"),
            (0x15, 100, True, "Charging (≈100%)"),
            (0x24, 100, False, "Full (100%)"),
            (0x25, 100, False, "Full (100%)"),
            (0x1F, None, True, "Charging"),
            (0xFF, None, False, "Unknown"),
        )
        for raw, percent, charging, label in cases:
            with self.subTest(raw=raw):
                identity = Identity(132, "7.2.3.9", raw, 0, 6)
                self.assertEqual(identity.battery_percent, percent)
                self.assertEqual(identity.battery_charging, charging)
                self.assertEqual(identity.battery_full, raw in (5, 0x24, 0x25))
                self.assertEqual(identity.battery_label, label)

    def test_wired_four_bars_with_charging_stopped_is_likely_full(self):
        identity = Identity(132, "7.2.3.9", 0x04, 1, 6)
        self.assertTrue(identity.battery_likely_full)
        self.assertFalse(identity.battery_full)
        self.assertEqual(identity.battery_percent, 80)
        self.assertEqual(identity.battery_label, "Likely full (4/5 bars)")
        self.assertFalse(Identity(132, "7.2.3.9", 0x14, 1, 6).battery_likely_full)
        self.assertFalse(Identity(132, "7.2.3.9", 0x04, 0, 6).battery_likely_full)
