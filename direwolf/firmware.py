# SPDX-License-Identifier: GPL-3.0-only
"""Vendor firmware lookup and the verified wired Direwolf 4 upgrade path."""

import fcntl
import hashlib
import json
import os
import re
import select
import struct
import zlib
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .library import backup_directory, save_backup, write_profile
from .protocol import Controller, SLOTS, frame
from .usb import DeviceError, Disconnected, USB, discover

APP_VERSION = "4.2.0.9"
ENDPOINT = "https://api.flydigi.com/pc/Update/firmware"
USB_ROOT = Path("/sys/bus/usb/devices")
HID_ROOT = Path("/sys/class/hidraw")
MIN_BATTERY = 40
INSTALL_WARNING = (
    "An interrupted update can leave the controller unresponsive. Automatic firmware rollback is unavailable. "
    f"Use a direct USB data cable and charge the controller to at least {MIN_BATTERY}%. "
    "Keep the computer on stable power and awake. Leave the controller connected and the updater open "
    "until firmware verification finishes."
)
VERIFIED_UPDATES = {
    (132, "7.2.3.9", "7.2.4.0"): "336027bff68b6ffc46f1af772335b79c9f6e44309a6a0e97c1f81aedc28d7873",
}
UPDATE_DESCRIPTOR = bytes.fromhex(
    "06 ef ff 09 00 a1 01 85 05 15 00 26 ff 00 95 3f 75 08 "
    "09 01 81 02 09 02 91 02 09 03 b1 02 c0"
)
CONFIG_DESCRIPTOR = bytes.fromhex(
    "06 a0 ff 09 01 a1 01 09 03 85 04 15 80 25 7f 35 00 45 ff "
    "75 08 95 1f 81 02 09 05 85 05 15 80 25 7f 35 00 45 ff 75 08 95 1f 91 02 c0"
)
RESULT = bytes.fromhex("05 02 03 00 06 ff")


@dataclass(frozen=True)
class Offer:
    version: str
    url: str
    notes: str


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_bytes(request, limit):
    with build_opener(NoRedirect()).open(request, timeout=20) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise DeviceError("Flydigi returned more data than expected.")
    return data


def version_tuple(version):
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,2}(\.[0-9]{1,2}){3}", version):
        raise DeviceError("Flydigi returned an invalid firmware version.")
    return tuple(map(int, version.split(".")))


def check_update(identity):
    payload = json.dumps(dict(device_code="fp4", device_id=identity.model,
                              app_version=APP_VERSION, main_chip=identity.firmware)).encode()
    response = json.loads(request_bytes(Request(ENDPOINT, data=payload, headers={
        "Content-Type": "application/json", "appversion": APP_VERSION,
    }), 65536))
    data = response.get("data") if isinstance(response, dict) else None
    if not isinstance(data, dict) or response.get("code") != 0 or data.get("device_code") != "fp4":
        raise DeviceError("Flydigi did not return a Direwolf 4 firmware result.")
    chips = data.get("chip_list")
    if chips == []:
        return None
    if not isinstance(chips, dict):
        raise DeviceError("Flydigi returned an invalid firmware result.")
    main = chips.get("main_chip")
    if main is None:
        return None
    if not isinstance(main, dict):
        raise DeviceError("Flydigi returned an invalid controller firmware entry.")
    version, minimum = main.get("version"), main.get("min_app_version")
    if version_tuple(version) <= version_tuple(identity.firmware):
        return None
    if minimum and version_tuple(minimum) > version_tuple(APP_VERSION):
        raise DeviceError(f"Flydigi requires Space Station {minimum} for this firmware lookup.")
    url, notes = main.get("url"), main.get("info")
    if not isinstance(url, str):
        raise DeviceError("Flydigi did not provide a firmware download URL.")
    return Offer(version, url, notes.strip() if isinstance(notes, str) else "")


def can_install(identity, offer):
    return (identity.model, identity.firmware, offer.version) in VERIFIED_UPDATES


def download_image(identity, offer):
    digest = VERIFIED_UPDATES[(identity.model, identity.firmware, offer.version)]
    url = urlsplit(offer.url)
    if (url.scheme, url.netloc) != ("https", "tencent-api.cdn.flydigi.com"):
        raise DeviceError("The firmware URL is outside the verified Flydigi download host.")
    image = request_bytes(offer.url, 16 * 65536)
    if hashlib.sha256(image).hexdigest() != digest:
        raise DeviceError("The download does not match the verified firmware SHA-256.")
    size, = struct.unpack_from("<I", image, 24)
    crc, = struct.unpack_from("<I", image, size - 4)
    if (size != len(image) or image[8:12] != b"KNLT" or offer.version.encode() not in image
            or crc != (zlib.crc32(image[:-4]) ^ 0xffffffff)):
        raise DeviceError("The firmware image failed its Telink header or CRC check.")
    return image


def crc16(data):
    value = 0xffff
    for byte in data:
        value ^= byte
        for _ in range(8):
            value = (value >> 1) ^ (0xa001 if value & 1 else 0)
    return value


def report(payload):
    return (bytes((5, 2, len(payload), 0)) + payload).ljust(64, b"\0")


def data_report(image, first):
    payload = bytearray()
    for index in range(first, min(first + 3, (len(image) + 15) // 16)):
        block = struct.pack("<H", index) + image[index * 16:(index + 1) * 16].ljust(16, b"\xff")
        payload.extend(block + struct.pack("<H", crc16(block)))
    return report(payload)


def send(fd, packet):
    if os.write(fd, packet) != len(packet):
        raise DeviceError("The controller received an incomplete HID report.")


def expect_reply(fd, expected, timeout):
    deadline = monotonic() + timeout
    while (remaining := deadline - monotonic()) > 0:
        if not select.select([fd], [], [], remaining)[0]:
            break
        packet = os.read(fd, 64)
        if not packet:
            raise DeviceError("The update interface disconnected.")
        if packet.startswith(RESULT) and len(packet) >= 7:
            if packet[6]:
                raise DeviceError(f"The controller rejected the firmware transfer (OTA result {packet[6]}).")
            if expected is None:
                return
            raise DeviceError("The controller reported completion before the final report.")
        if packet == expected:
            return
    raise DeviceError("Timed out waiting for the controller’s firmware acknowledgment.")


def transfer(fd, image, progress, finishing):
    start = report(bytes.fromhex("01 ff"))
    send(fd, start)
    expect_reply(fd, start, 3)
    packets = (len(image) + 15) // 16
    next_progress = 10
    for first in range(0, packets, 3):
        packet = data_report(image, first)
        send(fd, packet)
        expect_reply(fd, packet, 3)
        if min(first + 3, packets) * 100 >= next_progress * packets:
            progress(f"Transferring firmware · {next_progress}%")
            next_progress += 10
    last = packets - 1
    finishing()
    send(fd, report(struct.pack("<HHH", 0xff02, last, (-last) & 0xffff)))
    expect_reply(fd, None, 10)


def hid_interface(port, update):
    root = USB_ROOT / port
    try:
        identity = tuple((root / field).read_text().strip()
                         for field in ("idVendor", "idProduct", "manufacturer", "product"))
        if identity[:3] != ("04b4", "2412", "Flydigi") or "direwolf 4" not in identity[3].casefold():
            return None
        matches = []
        for entry in HID_ROOT.glob("hidraw*"):
            device = (entry / "device").resolve()
            if root.resolve() not in device.parents:
                continue
            descriptor = (device / "report_descriptor").read_bytes()
            if descriptor == (UPDATE_DESCRIPTOR if update else CONFIG_DESCRIPTOR):
                matches.append(Path("/dev") / entry.name)
        if len(matches) == 1:
            return matches[0]
    except FileNotFoundError:
        pass
    return None


def wait_for_update_interface(port):
    until = monotonic() + 10
    denied = None
    while monotonic() < until:
        path = hid_interface(port, update=True)
        if path:
            try:
                return os.open(path, os.O_RDWR | os.O_NONBLOCK)
            except FileNotFoundError:
                pass
            except PermissionError as error:
                denied = error
        sleep(0.2)
    if denied:
        raise DeviceError("Install the current Flydigi-Linux udev rules and reconnect.") from denied
    raise DeviceError("The expected Direwolf 4 update interface did not appear.")


def state_directory():
    return backup_directory().parent / "firmware"


def pending_ports():
    return sorted(path.stem for path in state_directory().glob("*.json"))


@contextmanager
def lock_port(port):
    if not re.fullmatch(r"\d+-\d+(\.\d+)*", port):
        raise DeviceError("Invalid controller USB port.")
    directory = state_directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / f"{port}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise DeviceError("A firmware operation already owns this USB port.") from error
        yield directory / f"{port}.json"


def validate_connection(identity):
    if identity.connection != 1:
        raise DeviceError("Connect the controller directly by USB cable to update firmware.")
    if (identity.battery_percent or 0) < MIN_BATTERY:
        raise DeviceError(f"Charge the controller to at least {MIN_BATTERY}% before updating.")


def wait_for_restart(port, original_address):
    address = USB_ROOT / port / "devnum"
    deadline = monotonic() + 8
    while monotonic() < deadline:
        try:
            if address.read_text() != original_address:
                return
        except FileNotFoundError:
            pass
        sleep(0.2)


def return_to_xinput(port, hardware_id, model):
    deadline = monotonic() + 15
    switched = None
    last_error = None
    while monotonic() < deadline:
        device = next((entry for entry in discover() if entry.port == port), None)
        if device:
            try:
                with USB(device) as transport:
                    controller = Controller(transport)
                    identity = controller.identify()
            except DeviceError as error:
                last_error = error
            else:
                if (controller.hardware_id.hex(), identity.model, identity.connection) != (hardware_id, model, 1):
                    raise DeviceError("The wired controller now on this port does not match the original controller.")
                return device, identity
        else:
            path = hid_interface(port, update=False)
            if path:
                try:
                    address = (USB_ROOT / port / "devnum").read_text()
                    if address != switched:
                        fd = os.open(path, os.O_RDWR)
                        try:
                            send(fd, b"\x05\xed".ljust(32, b"\0"))
                        finally:
                            os.close(fd)
                        switched = address
                except (OSError, DeviceError) as error:
                    last_error = error
        sleep(0.25)
    detail = f" {last_error}" if last_error else ""
    raise DeviceError(f"The controller did not return to USB XInput.{detail}")


def recovery_hint(port):
    return (f"Keep the same controller on USB port {port} and use Recover USB mode "
            f"or firmware recover --port {port}. If it stays unresponsive after reconnecting, "
            "use Flydigi Space Station or contact Flydigi support.")


def reconcile(port, journal, record):
    device, identity = return_to_xinput(port, record["hardware_id"], record["model"])
    if identity.firmware not in (record["previous"], record["target"]):
        raise DeviceError(f"The controller returned with unexpected firmware {identity.firmware}.")
    journal.unlink()
    return device, identity


def recover(port):
    """Restore XInput and identify which firmware boots, without flashing again."""
    with lock_port(port) as journal:
        if not journal.is_file():
            raise DeviceError("There is no pending firmware recovery on this USB port.")
        record = json.loads(journal.read_bytes())
        if (not isinstance(record, dict)
                or not isinstance(record.get("hardware_id"), str)
                or not re.fullmatch(r"[0-9a-f]{8}", record["hardware_id"])
                or not any(transition == (record.get("model"), record.get("previous"), record.get("target"))
                           for transition in VERIFIED_UPDATES)):
            raise DeviceError("The firmware recovery record is invalid. Use Flydigi Space Station or contact Flydigi support.")
        try:
            return reconcile(port, journal, record)
        except (DeviceError, OSError) as error:
            raise DeviceError(f"{error} {recovery_hint(port)}") from error


def install(device, expected_identity, offer, progress):
    """Back up profiles, flash a verified transition, and verify the resulting boot."""
    validate_connection(expected_identity)
    if not can_install(expected_identity, offer):
        raise DeviceError("This firmware transition has not been verified for Linux flashing.")
    with lock_port(device.port) as journal:
        if journal.exists():
            raise DeviceError(f"A previous firmware update needs recovery. {recovery_hint(device.port)}")
        progress("Downloading and verifying Flydigi firmware…")
        image = download_image(expected_identity, offer)
        commit_address = None

        def finishing():
            nonlocal commit_address
            commit_address = (USB_ROOT / device.port / "devnum").read_text()
            progress("Waiting for the controller to verify the firmware…")

        try:
            with USB(device) as transport:
                controller = Controller(transport)
                identity = controller.identify()
                validate_connection(identity)
                if (identity.model, identity.firmware) != (expected_identity.model, expected_identity.firmware):
                    raise DeviceError("The controller’s model or firmware changed before the update.")
                progress("Backing up all four onboard profiles…")
                for slot in SLOTS:
                    save_backup(slot, controller.inspect_profile(slot))
                record = dict(model=identity.model, hardware_id=controller.hardware_id.hex(),
                              previous=identity.firmware, target=offer.version)
                write_profile(journal, json.dumps(record).encode())
                progress("Switching the controller to USB update mode…")
                try:
                    transport.write(frame(0x17))
                except Disconnected:
                    pass
            fd = wait_for_update_interface(device.port)
            try:
                while select.select([fd], [], [], 0)[0]:
                    if not os.read(fd, 64):
                        raise DeviceError("The update interface disconnected before the transfer.")
                transfer(fd, image, progress, finishing)
            finally:
                os.close(fd)
            failure = None
        except (DeviceError, OSError, KeyboardInterrupt) as error:
            if not journal.exists():
                raise
            failure = str(error) or "The firmware update was interrupted."
        progress("Checking the controller’s firmware in XInput…")
        try:
            if commit_address is not None:
                wait_for_restart(device.port, commit_address)
            new_device, identity = reconcile(device.port, journal, record)
        except (DeviceError, OSError) as error:
            details = f"{failure} " if failure else ""
            raise DeviceError(f"{details}{error} {recovery_hint(device.port)}") from error
        if identity.firmware == offer.version:
            return new_device, identity
        details = f"{failure} " if failure else ""
        raise DeviceError(f"{details}The controller is working on its previous firmware {identity.firmware}.")
