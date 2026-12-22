# SPDX-License-Identifier: GPL-3.0-only
"""Legacy XInput command framing and onboard profile transactions."""

from contextlib import suppress
from dataclasses import dataclass
from itertools import groupby
from random import randrange
from time import monotonic, sleep

from .usb import DeviceError, Disconnected, USB, discover

class IncompleteProfile(DeviceError):
    pass


class ReplyTimeout(DeviceError):
    pass


MODELS = {132, 146, 147, 148, 151}
SLOTS = range(4)
SWITCH_SLOTS = range(len(SLOTS), 2 * len(SLOTS))
PROFILE_SLOTS = range(SWITCH_SLOTS.stop)
REPORT_RATES = {1: 1000, 2: 500}
STANDBY_MINUTES = (1, 5, 10, 15, 30, 60, 120, 180)
MAX_PARCELS = 128
PROFILE_READ_SECONDS = 4.5


def profile_slot_label(slot):
    return f"Switch slot {slot - SWITCH_SLOTS.start + 1}" if slot in SWITCH_SLOTS else f"PC slot {slot + 1}"

# Reply offset, enabled value, and write command before its value byte.
HARDWARE_TOGGLES = {
    "quick_switch": (5, 1, (0xA2,)),
    "turbo_function": (1, 0, (0x50, 0x06)),
    "joystick_debounce": (2, 0, (0x50, 0x08)),
    "automatic_calibration": (3, 0, (0x50, 0x09)),
    "rebounce": (9, 0, (0x50, 0x0E)),
    "dock_smart_sleep": (11, 1, (0x50, 0x10)),
}


def frame(command, payload=b""):
    if len(payload) > 12:
        raise ValueError("XInput command payload exceeds 12 bytes.")
    body = (bytes((0xA5, command)) + payload).ljust(14, b"\0")
    return body + bytes((sum(body) & 255,))


@dataclass(frozen=True)
class HardwareSettings:
    standby_minutes: int
    report_rate: int | None
    quick_switch: bool | None
    turbo_function: bool | None = None
    joystick_debounce: bool | None = None
    automatic_calibration: bool | None = None
    rebounce: bool | None = None
    dock_smart_sleep: bool | None = None


@dataclass(frozen=True)
class Identity:
    model: int
    firmware: str
    battery: int
    connection: int
    motion_sensor: int

    @property
    def battery_level(self):
        level = self.battery & 0x0F
        return level if self.battery >> 4 in (0, 1, 2) and level <= 5 else None

    @property
    def battery_percent(self):
        level = self.battery_level
        if self.battery_full:
            return 100
        return level * 20 if level is not None else None

    @property
    def battery_full(self):
        level = self.battery_level
        return self.battery_likely_full or (
            level is not None and (self.battery >> 4 == 2 or (level == 5 and not self.battery_charging))
        )

    @property
    def battery_charging(self):
        return self.battery == 6 or self.battery >> 4 == 1

    @property
    def battery_likely_full(self):
        # The wired FP4 reported 0x04 with the full-charge light on.
        return self.connection == 1 and self.battery == 0x04

    @property
    def battery_low(self):
        return self.battery >> 4 == 0 and self.battery_level in (0, 1)

    @property
    def battery_label(self):
        level = self.battery_level
        if self.battery_full:
            return "Full (100%)"
        if self.battery_charging:
            return "Charging" if level is None else f"Charging ({level}/5 bars)"
        if level is None:
            return "Unknown"
        if self.battery_low:
            return "Critical (0/5 bars)" if level == 0 else "Low (1/5 bars)"
        if level == 4:
            return "High (4/5 bars)"
        return f"{level}/5 bars"

    @property
    def connection_label(self):
        return {0: "2.4 GHz receiver", 1: "USB cable"}.get(self.connection, f"USB · mode {self.connection}")


class Controller:
    def __init__(self, transport):
        self.transport = transport
        self.identity = None
        self.hardware_id = None

    def _send(self, command, *payload):
        self.transport.write(frame(command, bytes(payload)))

    def _responses(self, seconds):
        deadline = monotonic() + seconds
        while (remaining := deadline - monotonic()) > 0:
            report = self.transport.read(max(1, min(100, int(remaining * 1000))))
            if len(report) >= 16 and report[14] == 0xA5:
                yield report[15], report[16:]

    def _expect(self, commands, accept=lambda data: True, seconds=1.0):
        for command, data in self._responses(seconds):
            if command in commands and accept(data):
                return data
        expected = "/".join(f"0x{command:02x}" for command in commands)
        raise ReplyTimeout(f"Controller did not reply to {expected}. Make sure it is awake and in USB XInput mode.")

    def identify(self):
        self._send(0x10, randrange(256))
        try:
            data = self._expect((0x10,), lambda data: len(data) >= 11, seconds=0.6)
        except ReplyTimeout:
            self._send(0x10, randrange(256))
            data = self._expect((0x10,), lambda data: len(data) >= 11)
        model = data[0]
        if model not in MODELS:
            raise DeviceError(f"Device returned model ID {model}, outside the Direwolf 4 family.")
        high, low = data[6], data[5]
        firmware = f"{high >> 4}.{high & 15}.{low >> 4}.{low & 15}"
        self.hardware_id = data[1:5]
        self.identity = Identity(model, firmware, data[7], data[9], data[10])
        return self.identity

    def _require_identity(self):
        if self.identity is None:
            self.identify()

    @staticmethod
    def _validate_slot(slot):
        if slot not in SLOTS:
            raise ValueError("Choose an onboard PC slot from 1 to 4.")

    def active_slot(self):
        slot = self._profile_cursor()
        if slot not in SLOTS:
            raise DeviceError("The controller is reporting a Switch slot. Make a PC slot active and try again.")
        return slot

    def _profile_cursor(self):
        self._require_identity()
        self._send(0x20)
        try:
            return self._expect((0x20,), lambda data: bool(data) and data[0] in PROFILE_SLOTS, seconds=0.35)[0]
        except ReplyTimeout:
            self._send(0x10, randrange(256))
            return self._expect(
                (0x10,), lambda data: len(data) > 11 and data[0] == self.identity.model and data[11] in PROFILE_SLOTS
            )[11]

    def select_slot(self, slot):
        self._validate_slot(slot)
        with suppress(ReplyTimeout):
            if self._profile_cursor() == slot:
                return
        self._send(0x50, 5, slot)
        try:
            self._expect((0x50,), lambda data: data[:2] == b"\x05\x01", seconds=0.8)
        except ReplyTimeout:
            pass  # The receiver may suppress an identical acknowledgement.
        for _ in range(3):
            with suppress(ReplyTimeout):
                if self._profile_cursor() == slot:
                    sleep(0.35)
                    return
            sleep(0.2)
        raise DeviceError(f"Could not activate slot {slot + 1}.")

    def inspect_profile(self, slot):
        original = self.active_slot()
        if slot in SWITCH_SLOTS:
            return self.reload_profile(slot, original)
        try:
            self.select_slot(slot)
            return self.read_profile(slot)
        finally:
            if slot != original:
                self.select_slot(original)

    def read_profile(self, slot):
        if slot not in PROFILE_SLOTS:
            raise ValueError("Choose a PC or Switch profile slot from 1 to 4.")
        self._require_identity()
        parcels = {}
        declared = None
        known = {b"\x00\x03": 79, b"\x01\x03": 84, b"\x00\x02": 77}
        for attempt in range(4):
            if attempt:
                # Receiving can drop parcels over the radio. Interleave a
                # status query to keep firmware from suppressing the request.
                with suppress(ReplyTimeout):
                    self._profile_cursor()
            self._send(0x21, slot)
            # The receiver can deliver parcels only once every ~30 ms.
            for command, data in self._responses(PROFILE_READ_SECONDS):
                if command != 0x22 or len(data) < 11:
                    continue
                index = data[0]
                if index == 0xFF:
                    if 1 <= data[1] <= MAX_PARCELS:
                        declared = data[1]
                elif index < MAX_PARCELS:
                    parcel = bytes(data[1:11])
                    if index in parcels and parcels[index] != parcel:
                        raise DeviceError("The controller returned conflicting profile parcels. Try reloading.")
                    parcels[index] = parcel
                    if index == 0:
                        declared = known.get(parcel[:2]) or (
                            parcel[2] if 1 <= parcel[2] <= MAX_PARCELS else declared
                        )
                # Keep receiving through this attempt's final parcel. A retry
                # can fill a gap early while the remaining replies are in flight.
                if declared is not None and index == declared - 1:
                    break
            if declared is not None and set(parcels) == set(range(declared)):
                return b"".join(parcels[i] for i in range(declared))
        raise IncompleteProfile(
            f"{profile_slot_label(slot)} returned {len(parcels)} of {declared or 'an unknown number of'} profile parcels."
        )

    def _write_parcels(self, slot, before, after):
        changed = [i for i in range(len(before) // 10) if before[i * 10:i * 10 + 10] != after[i * 10:i * 10 + 10]]
        for _, group in groupby(enumerate(changed), lambda item: item[1] - item[0]):
            run = [index for _, index in group]
            self._send(0x23, run[0], len(run), 0xA0, slot)
            self._expect((0x23,), lambda data: bool(data) and data[0] == 0)
            for relative, index in enumerate(run):
                parcel = after[index * 10:index * 10 + 10]
                self._send(0x24, *parcel, 0xA0, relative)
                self._expect((0x24,), lambda data: data[:11] == bytes((relative + 1,)) + parcel)

    def _write_switch_profile(self, slot, profile):
        # Switch slots accept a full mapping transfer and save it without the PC flash command.
        for attempt in range(4):
            self._send(0x25, len(profile) // 10, 0xA0, slot)
            try:
                self._expect((0x25, 0x23), lambda data: bool(data) and data[0] == 0)
                break
            except ReplyTimeout:
                if attempt == 3:
                    raise
                self.identify()
        for index in range(len(profile) // 10):
            parcel = profile[index * 10:(index + 1) * 10]
            expected = bytes((index + 1,)) + parcel
            for attempt in range(3):
                self._send(0x24, *parcel, 0xA0, index)
                try:
                    self._expect((0x24,), lambda data: data[:11] == expected, seconds=0.6)
                    break
                except ReplyTimeout:
                    if attempt == 2:
                        raise

    def reload_profile(self, slot, original):
        if slot in SWITCH_SLOTS:
            try:
                return self.read_profile(slot)
            finally:
                # The firmware's reported cursor follows the last bank read.
                self.select_slot(original)
        try:
            if self.active_slot() == slot:
                self.select_slot((slot + 1) % 4)
            self.select_slot(slot)
            return self.read_profile(slot)
        finally:
            if original != slot:
                self.select_slot(original)

    def save_profile(self, slot, before, after, backup, progress=lambda _: None):
        if slot not in PROFILE_SLOTS:
            raise ValueError("Choose a PC or Switch profile slot from 1 to 4.")
        if (len(before) != 840 or len(after) != 840
                or before[:3] != b"\x01\x03\x54" or before[:3] != after[:3]
                or before[225:227] != after[225:227]):
            raise ValueError("Save requires a matching Direwolf 4 profile and its original revision.")
        original = self.active_slot()
        if slot in SWITCH_SLOTS:
            return self._save_switch_profile(slot, original, before, after, backup, progress)
        backup_path = None
        revision = None
        try:
            progress("Checking the onboard profile…")
            self.select_slot(slot)
            live = self.read_profile(slot)
            if live != before:
                raise DeviceError("The onboard profile changed. Export your edits, then reload the slot.")
            if before == after:
                self.select_slot(original)
                return live
            progress("Backing up the original profile…")
            backup_path = backup(live)
            self._send(0x50, 2, slot)
            # The reply carries the revision but no slot number.
            previous = self._expect((0x50,), lambda data: len(data) >= 3 and data[0] == 2)
            if previous[1:3] != live[225:227]:
                raise DeviceError("The onboard profile revision changed. Export your edits, then reload the slot.")
            version = (int.from_bytes(previous[1:3], "little") + 1) & 0xFFFF
            progress("Writing changed settings…")
            self._write_parcels(slot, before, after)
            # A mapping read here can invalidate the pending flash commit.
            revision = version.to_bytes(2, "little")
            progress("Saving to controller memory…")
            self._send(0x50, 3, *revision)
            try:
                self._expect((0x50,), lambda data: data[:2] == b"\x03\x01", seconds=4)
            except ReplyTimeout:
                pass  # The receiver can drop the acknowledgement after committing.
            sleep(1)
            progress("Reloading the slot to verify the save…")
            saved = self.reload_profile(slot, original)
        except Disconnected as error:
            raise InterruptedSave(original, revision, backup_path, error) from error
        except (DeviceError, OSError) as error:
            if revision is not None:
                raise InterruptedSave(original, revision, backup_path, error) from error
            try:
                if backup_path is not None:
                    self.reload_profile(slot, original)
                elif original != slot:
                    self.select_slot(original)
            except DeviceError as cleanup:
                error.add_note(f"Could not restore the active slot: {cleanup}")
                raise DeviceError(f"{error} Could not restore active slot {original + 1}.") from error
            raise
        return verify_saved(before, after, revision, saved, backup_path)

    def _save_switch_profile(self, slot, original, before, after, backup, progress):
        progress("Checking the Switch profile…")
        if self.reload_profile(slot, original) != before:
            raise DeviceError("The onboard profile changed. Export your edits, then reload the slot.")
        if before == after:
            return before
        progress("Backing up the original Switch profile…")
        backup_path = backup(before)
        try:
            progress("Writing the Switch profile…")
            self._write_switch_profile(slot, after)
            sleep(0.6)
            progress("Reloading the Switch slot to verify the save…")
            saved = self.reload_profile(slot, original)
        except (DeviceError, OSError) as error:
            raise InterruptedSave(original, None, backup_path, error) from error
        return verify_saved(before, after, None, saved, backup_path, switch=True)

    def hardware_settings(self):
        self._require_identity()
        self._send(0x50, 7)
        data = self._expect((0x50,), lambda data: len(data) >= 7 and data[0] == 7)
        toggles = {
            name: data[offset] == on if offset < len(data) and data[offset] in (0, 1) else None
            for name, (offset, on, _) in HARDWARE_TOGGLES.items()
        }
        return HardwareSettings(data[4], REPORT_RATES.get(data[6]), **toggles)

    def report_rate_setting(self):
        return self.hardware_settings().report_rate

    def sleep_minutes(self):
        self._require_identity()
        self._send(0x30, 4)
        try:
            return self._expect((0x30,), lambda data: len(data) >= 2 and data[0] == 4, seconds=0.4)[1]
        except ReplyTimeout:
            return self.hardware_settings().standby_minutes

    def report_rate(self, duration=3.0):
        self._require_identity()
        timestamps = []
        deadline = monotonic() + duration
        while (remaining := deadline - monotonic()) > 0:
            report = self.transport.read(max(1, min(100, int(remaining * 1000))))
            if len(report) >= 14 and report[:2] == b"\x00\x14" and report[14:15] != b"\xa5":
                timestamps.append(monotonic())
        if len(timestamps) < 2:
            raise DeviceError("Too few USB reports. Move a stick continuously during the test.")
        return round((len(timestamps) - 1) / (timestamps[-1] - timestamps[0]))

    def rumble(self, left, right):
        self._require_identity()
        try:
            self._send(0x12, left, right)
            sleep(0.25)
        finally:
            self._send(0x12, 0, 0)



class InterruptedSave(DeviceError):
    def __init__(self, original, revision, backup, error):
        super().__init__(str(error))
        self.original = original
        self.revision = revision
        self.backup = backup


def verify_saved(before, after, revision, saved, backup, *, switch=False):
    expected = after if switch else after[:225] + revision + after[227:] if revision is not None else None
    if saved == expected:
        return saved
    location = f" Backup: {backup}." if backup else ""
    if saved == before:
        raise DeviceError("The original profile is still onboard. Your edits are available to retry." + location)
    raise DeviceError("Readback did not match the requested profile. Export your edits and reload the slot." + location)


def save_onboard(device, model, hardware_id, slot, before, after, backup, progress):
    attached = next((item for item in discover() if item.port == device.port), device)
    try:
        with USB(attached) as transport:
            controller = Controller(transport)
            if controller.identify().model != model or controller.hardware_id != hardware_id:
                raise DeviceError("A different controller is connected. Export your edits before loading it.")
            return attached, controller.save_profile(slot, before, after, backup, progress)
    except InterruptedSave as interrupted:
        progress("Waiting for the controller to verify the save…")
        deadline = monotonic() + 12
        while monotonic() < deadline:
            sleep(0.6)
            candidate = next((item for item in discover() if item.port == device.port), None)
            if candidate is None:
                continue
            try:
                with USB(candidate) as transport:
                    controller = Controller(transport)
                    if controller.identify().model != model or controller.hardware_id != hardware_id:
                        continue
                    saved = controller.reload_profile(slot, interrupted.original)
            except DeviceError:
                continue
            return candidate, verify_saved(before, after, interrupted.revision, saved, interrupted.backup,
                                           switch=slot in SWITCH_SLOTS)
        location = f" Backup: {interrupted.backup}." if interrupted.backup else ""
        raise DeviceError(
            f"Couldn't verify {profile_slot_label(slot)} after reconnecting. Your edits are still available to export."
            + location
        ) from interrupted


def change_report_rate(device, hertz):
    code = next((value for value, rate in REPORT_RATES.items() if rate == hertz), None)
    if code is None:
        raise ValueError("Choose a supported polling rate.")
    return change_hardware_setting(device, Controller.report_rate_setting, hertz, (0x50, 10, code))


def change_standby(device, minutes):
    if minutes not in STANDBY_MINUTES:
        raise ValueError("Choose a supported standby interval.")
    return change_hardware_setting(device, Controller.sleep_minutes, minutes, (0x30, 5, minutes))


def change_quick_switch(device, enabled):
    return change_hardware_toggle(device, "quick_switch", enabled)


def change_hardware_toggle(device, name, enabled):
    _, on, command = HARDWARE_TOGGLES[name]

    def read(controller):
        value = getattr(controller.hardware_settings(), name)
        if value is None:
            raise DeviceError("The controller did not report this setting.")
        return value

    return change_hardware_setting(device, read, enabled, (*command, on if enabled else 1 - on))


def change_hardware_setting(device, read_setting, expected, command):
    with USB(device) as transport:
        controller = Controller(transport)
        identity = controller.identify()
        hardware_id = controller.hardware_id
        if read_setting(controller) == expected:
            return device
        try:
            controller._send(*command)
        except Disconnected:
            pass  # The receiver can reset before USB reports transfer completion.
    deadline = monotonic() + 12
    while monotonic() < deadline:
        sleep(0.6)
        candidate = next((item for item in discover() if item.port == device.port), None)
        if candidate is None:
            continue
        try:
            with USB(candidate) as transport:
                controller = Controller(transport)
                if controller.identify().model != identity.model or controller.hardware_id != hardware_id:
                    continue
                if read_setting(controller) == expected:
                    return candidate
        except DeviceError:
            continue
    raise DeviceError("Could not verify the new value. Refresh devices and read the current setting.")
