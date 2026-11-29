# SPDX-License-Identifier: GPL-3.0-only
"""Discover a named Direwolf 4 and temporarily claim its XInput interface."""

import ctypes as C
import os
from dataclasses import dataclass
from pathlib import Path


class DeviceError(Exception):
    pass


class Disconnected(DeviceError):
    pass


@dataclass(frozen=True)
class Device:
    port: str
    bus: int
    address: int
    product: str

    @property
    def node(self):
        return Path(f"/dev/bus/usb/{self.bus:03}/{self.address:03}")


def discover(root=Path("/sys/bus/usb/devices")):
    devices = []
    for path in sorted(root.iterdir()) if root.is_dir() else ():
        try:
            def attribute(name):
                return (path / name).read_text().strip()

            if (attribute("idVendor"), attribute("idProduct")) != ("045e", "028e"):
                continue
            product = attribute("product")
            if attribute("manufacturer").casefold() != "flydigi" or "direwolf 4" not in product.casefold():
                continue
            interface = root / (path.name + ":1.0")
            if not (interface / "ep_05").is_dir() or not (interface / "ep_81").is_dir():
                continue
            devices.append(Device(path.name, int(attribute("busnum")), int(attribute("devnum")), product))
        except OSError:
            continue
    return devices


class USB:
    def __init__(self, device):
        self.device = device
        self.context = C.c_void_p()
        self.handle = None
        self.claimed = False

    def _check(self, result, operation):
        if result == -3:
            raise DeviceError(f"{operation}: access denied for {self.device.node}. Install the udev rule and reconnect.")
        if result == -4:
            raise Disconnected("The controller's USB interface disconnected.")
        if result < 0:
            raise DeviceError(f"{operation}: {self.lib.libusb_error_name(result).decode()}")
        return result

    def __enter__(self):
        if self.device not in discover():
            raise DeviceError("The selected controller disconnected. Refresh the device list.")
        if not self.device.node.exists():
            raise DeviceError(f"{self.device.node} is unavailable. Run from your Linux desktop.")
        if not os.access(self.device.node, os.W_OK | os.R_OK):
            raise DeviceError(f"{self.device.node} needs read and write access. Install the udev rule and reconnect.")
        try:
            self.lib = C.CDLL("libusb-1.0.so.0")
        except OSError as error:
            raise DeviceError("Install the libusb 1.0 runtime.") from error
        pointer = C.c_void_p
        signatures = {
            "init": (C.c_int, [C.POINTER(pointer)]),
            "exit": (None, [pointer]),
            "get_device_list": (C.c_ssize_t, [pointer, C.POINTER(C.POINTER(pointer))]),
            "free_device_list": (None, [C.POINTER(pointer), C.c_int]),
            "get_bus_number": (C.c_uint8, [pointer]),
            "get_device_address": (C.c_uint8, [pointer]),
            "open": (C.c_int, [pointer, C.POINTER(pointer)]),
            "close": (None, [pointer]),
            "set_auto_detach_kernel_driver": (C.c_int, [pointer, C.c_int]),
            "claim_interface": (C.c_int, [pointer, C.c_int]),
            "release_interface": (C.c_int, [pointer, C.c_int]),
            "interrupt_transfer": (C.c_int, [pointer, C.c_ubyte, pointer, C.c_int, C.POINTER(C.c_int), C.c_uint]),
            "error_name": (C.c_char_p, [C.c_int]),
        }
        for name, (result, arguments) in signatures.items():
            function = getattr(self.lib, "libusb_" + name)
            function.restype = result
            function.argtypes = arguments

        self._check(self.lib.libusb_init(C.byref(self.context)), "Initialize USB")
        try:
            devices = C.POINTER(pointer)()
            count = self._check(self.lib.libusb_get_device_list(self.context, C.byref(devices)), "Enumerate USB")
            try:
                for index in range(count):
                    candidate = devices[index]
                    if (self.lib.libusb_get_bus_number(candidate), self.lib.libusb_get_device_address(candidate)) == (
                        self.device.bus, self.device.address
                    ):
                        handle = pointer()
                        self._check(self.lib.libusb_open(candidate, C.byref(handle)), "Open USB")
                        self.handle = handle
                        break
            finally:
                self.lib.libusb_free_device_list(devices, 1)
            if not self.handle or self.device not in discover():
                raise DeviceError("The selected controller disconnected.")
            self._check(self.lib.libusb_set_auto_detach_kernel_driver(self.handle, 1), "Enable temporary interface claim")
            self._check(self.lib.libusb_claim_interface(self.handle, 0), "Claim controller interface")
            self.claimed = True
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *_):
        if self.claimed:
            self.lib.libusb_release_interface(self.handle, 0)
        if self.handle:
            self.lib.libusb_close(self.handle)
        self.lib.libusb_exit(self.context)

    def _transfer(self, endpoint, data, timeout_ms):
        transferred = C.c_int()
        result = self.lib.libusb_interrupt_transfer(
            self.handle, endpoint, data, len(data), C.byref(transferred), timeout_ms
        )
        if result == -7 and endpoint == 0x81:
            return b""
        self._check(result, "Receive report" if endpoint == 0x81 else "Send report")
        if endpoint == 0x05 and transferred.value != len(data):
            raise DeviceError("Incomplete USB write.")
        return data.raw[:transferred.value]

    def write(self, packet):
        self._transfer(0x05, C.create_string_buffer(packet, len(packet)), 500)

    def read(self, timeout_ms):
        return self._transfer(0x81, C.create_string_buffer(64), timeout_ms)
