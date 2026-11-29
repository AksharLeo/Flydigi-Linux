# SPDX-License-Identifier: GPL-3.0-only
"""Read Linux evdev controller events while xpad continues serving games."""

import fcntl
import os
import struct
from contextlib import suppress
from pathlib import Path

from .usb import DeviceError

AXES = {0: "Left stick X", 1: "Left stick Y", 2: "Left trigger", 3: "Right stick X",
        4: "Right stick Y", 5: "Right trigger", 6: "Throttle", 7: "Rudder",
        16: "D-pad X", 17: "D-pad Y"}
KEYS = {304: "A", 305: "B", 307: "X", 308: "Y", 310: "LB", 311: "RB", 312: "LT",
        313: "RT", 314: "View", 315: "Menu", 316: "Home", 317: "L3", 318: "R3",
        544: "D-pad Up", 545: "D-pad Down", 546: "D-pad Left", 547: "D-pad Right"}
EVENT = struct.Struct("@llHHi")
AXIS_INFO = struct.Struct("=6i")


class InputState:
    def __init__(self):
        self.axes = {}
        self.keys = set()

    def update(self, events):
        for kind, name, value in events:
            if kind == "axis":
                self.axes[name] = value
            elif value:
                self.keys.add(name)
            else:
                self.keys.discard(name)

    def pressed_buttons(self):
        hat_x, hat_y = self.axes.get("D-pad X", .5), self.axes.get("D-pad Y", .5)
        return self.keys | {name for name, pressed in (
            ("D-pad Left", hat_x < .25), ("D-pad Right", hat_x > .75),
            ("D-pad Up", hat_y < .25), ("D-pad Down", hat_y > .75),
            ("LT", self.axes.get("Left trigger", 0) > .12),
            ("RT", self.axes.get("Right trigger", 0) > .12),
        ) if pressed}


def input_paths(device, virtual):
    port = Path("/sys/bus/usb/devices", device.port).resolve()
    for path in sorted(Path("/sys/class/input").glob("event*")):
        if virtual:
            try:
                if (path / "device/phys").read_text().strip() != f"direwolf-gyro/{device.port}":
                    continue
            except OSError:
                continue
        elif port not in path.resolve().parents:
            continue
        yield Path("/dev/input", path.name)


class Joystick:
    def __init__(self, device, virtual=False):
        candidates = list(input_paths(device, virtual))
        if not candidates:
            raise DeviceError("The gyro gamepad is not ready yet." if virtual
                              else "No Linux input node for this controller. Check the xpad driver.")
        self.fd = None
        self.axes = {}
        self.initial = []
        for path in candidates:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self.fd = fd
            for code, name in AXES.items():
                info = bytearray(AXIS_INFO.size)
                try:
                    fcntl.ioctl(fd, 0x80004500 | AXIS_INFO.size << 16 | (0x40 + code), info, True)
                except OSError:
                    continue
                value, minimum, maximum, *_ = AXIS_INFO.unpack(info)
                if maximum > minimum:
                    self.axes[code] = minimum, maximum
                    self.initial.append(("axis", name, self.axis_value(code, value)))
            if 0 in self.axes and 1 in self.axes:
                keys = bytearray(96)
                try:
                    fcntl.ioctl(fd, 0x80004518 | len(keys) << 16, keys, True)
                except OSError:
                    pass
                else:
                    self.initial.extend(("button", name, bool(keys[code // 8] & (1 << (code % 8))))
                                        for code, name in KEYS.items())
                return
            self.close()
            self.axes.clear()
            self.initial.clear()
        raise DeviceError("Cannot open the controller's evdev axes. Check the desktop joystick permissions.")

    def axis_value(self, code, value):
        minimum, maximum = self.axes[code]
        return max(0.0, min(1.0, (value - minimum) / (maximum - minimum)))

    def events(self):
        events, self.initial = self.initial, []
        try:
            data = os.read(self.fd, EVENT.size * 128)
        except BlockingIOError:
            return events
        if not data:
            raise DeviceError("The controller disconnected.")
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            if kind == 3 and code in self.axes:
                events.append(("axis", AXES[code], self.axis_value(code, value)))
            elif kind == 1:
                events.append(("button", KEYS.get(code, f"Button {code}"), value))
        return events

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


class VibrationPreview:
    """Play or refresh one Linux rumble effect for both grip motors."""

    def __init__(self, device, virtual=False):
        try:
            from evdev import InputDevice, ecodes, ff
        except ImportError as error:
            raise DeviceError("Install python-evdev to use continuous vibration.") from error
        self.codes, self.ff = ecodes, ff
        self.effect_id = -1
        self.effect_settings = None
        for path in input_paths(device, virtual):
            try:
                gamepad = InputDevice(str(path))
            except OSError:
                continue
            try:
                effects = gamepad.capabilities().get(ecodes.EV_FF, ())
            except OSError:
                effects = ()
            if ecodes.FF_RUMBLE in effects:
                self.gamepad = gamepad
                return
            gamepad.close()
        raise DeviceError("No Linux rumble device for this controller. Check the gamepad driver and permissions.")

    def play(self, left, right, duration=1500):
        if (left, right, duration) != self.effect_settings:
            ff = self.ff
            strong, weak = (round(min(100, value) * 65535 / 100) for value in (left, right))
            effect = ff.Effect(self.codes.FF_RUMBLE, self.effect_id, 0, ff.Trigger(0, 0),
                               ff.Replay(duration, 0), ff.EffectType(ff_rumble_effect=ff.Rumble(strong, weak)))
            self.effect_id = self.gamepad.upload_effect(effect)
            self.effect_settings = left, right, duration
        self.gamepad.write(self.codes.EV_FF, self.effect_id, 1)

    def close(self):
        if self.effect_id >= 0:
            with suppress(OSError):
                self.gamepad.write(self.codes.EV_FF, self.effect_id, 0)
            with suppress(OSError):
                self.gamepad.erase_effect(self.effect_id)
        self.gamepad.close()
