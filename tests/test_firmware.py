# SPDX-License-Identifier: GPL-3.0-only

import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from direwolf import firmware
from direwolf.protocol import Identity
from direwolf.usb import Device, DeviceError


PREVIOUS = Identity(132, "7.2.3.9", 4, 1, 6)
TARGET = replace(PREVIOUS, firmware="7.2.4.0")
OFFER = firmware.Offer(TARGET.firmware, "https://tencent-api.cdn.flydigi.com/example", "")
DEVICE = Device("1-2", 1, 17, "Flydigi Direwolf 4")
RECORD = dict(model=132, hardware_id="01234567", previous=PREVIOUS.firmware, target=TARGET.firmware)


class FirmwareTest(unittest.TestCase):
    def test_check_returns_offer_only_if_newer(self):
        for entry, expected in ((None, None), (dict(version=PREVIOUS.firmware), None),
                                (dict(version=OFFER.version, url=OFFER.url), OFFER)):
            with self.subTest(entry=entry):
                response = dict(code=0, data=dict(device_code="fp4", chip_list=dict(main_chip=entry)))
                with patch.object(firmware, "request_bytes", return_value=json.dumps(response).encode()) as request:
                    self.assertEqual(firmware.check_update(PREVIOUS), expected)
                self.assertEqual(json.loads(request.call_args.args[0].data)["main_chip"], PREVIOUS.firmware)

    def test_install_requires_verified_transition_and_wired_charge(self):
        with patch.object(firmware, "download_image") as download:
            for identity in (replace(PREVIOUS, model=146), replace(PREVIOUS, firmware="7.2.3.8"),
                             replace(PREVIOUS, connection=0), replace(PREVIOUS, battery=1)):
                with self.subTest(identity=identity), self.assertRaises(DeviceError):
                    firmware.install(DEVICE, identity, OFFER, Mock())
            download.assert_not_called()

    def test_failed_ack_aborts_before_end(self):
        with patch.object(firmware, "send") as send, patch.object(
            firmware, "expect_reply", side_effect=[None, DeviceError("missing acknowledgment")]
        ):
            finishing = Mock()
            with self.assertRaisesRegex(DeviceError, "missing acknowledgment"):
                firmware.transfer(9, bytes(range(64)), Mock(), finishing)
            self.assertEqual(send.call_count, 2)
            self.assertEqual(send.call_args_list[0].args[1][:6], bytes.fromhex("05 02 02 00 01 ff"))
            finishing.assert_not_called()

    def test_transfer_commits_only_after_data_acks(self):
        with patch.object(firmware, "send") as send, patch.object(firmware, "expect_reply") as ack:
            finishing = Mock(side_effect=lambda: self.assertEqual(ack.call_count, 3))
            firmware.transfer(9, bytes(range(64)), Mock(), finishing)
            self.assertEqual(firmware.crc16(b"123456789"), 0x4b37)
            self.assertEqual(send.call_args.args[1][:10], bytes.fromhex("05 02 06 00 02 ff 03 00 fd ff"))
            self.assertEqual(ack.call_args.args, (9, None, 10))

    def test_recovery_keeps_record_if_controller_cannot_be_verified(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(
            firmware, "state_directory", return_value=Path(directory)
        ):
            journal = Path(directory) / "1-2.json"
            journal.write_text(json.dumps(RECORD))
            with patch.object(firmware, "return_to_xinput", side_effect=DeviceError("disconnected")):
                with self.assertRaisesRegex(DeviceError, "disconnected"):
                    firmware.recover(DEVICE.port)
            self.assertTrue(journal.is_file())
            with patch.object(firmware, "return_to_xinput", return_value=(DEVICE, PREVIOUS)) as restore:
                self.assertEqual(firmware.recover(DEVICE.port), (DEVICE, PREVIOUS))
            restore.assert_called_once_with(DEVICE.port, RECORD["hardware_id"], 132)
            self.assertFalse(journal.exists())

    def test_failed_transfer_checks_actual_firmware_and_does_not_retry(self):
        fd = os.open(os.devnull, os.O_RDONLY)
        with tempfile.TemporaryDirectory() as directory, patch.multiple(
            firmware, state_directory=Mock(return_value=Path(directory)),
            download_image=Mock(return_value=b"image"), USB=MagicMock(), Controller=Mock(),
            save_backup=Mock(), wait_for_update_interface=Mock(return_value=fd),
            transfer=Mock(side_effect=DeviceError("interrupted")),
            return_to_xinput=Mock(return_value=(DEVICE, PREVIOUS)),
        ), patch.object(firmware.select, "select", return_value=([], [], [])):
            controller = firmware.Controller.return_value
            controller.identify.return_value = PREVIOUS
            controller.hardware_id = bytes.fromhex(RECORD["hardware_id"])
            controller.inspect_profile.return_value = b"profile"
            with self.assertRaisesRegex(DeviceError, "working on its previous firmware"):
                firmware.install(DEVICE, PREVIOUS, OFFER, Mock())
            self.assertEqual(firmware.save_backup.call_count, 4)
            firmware.transfer.assert_called_once()
            self.assertEqual(firmware.pending_ports(), [])
