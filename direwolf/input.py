# SPDX-License-Identifier: GPL-3.0-only
"""Read Linux evdev events without grabbing the controller from games."""

import fcntl
import os
import struct
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from .usb import DeviceError

AXES = {0: "Left stick X", 1: "Left stick Y", 2: "Left trigger", 3: "Right stick X",
        4: "Right stick Y", 5: "Right trigger", 6: "Throttle", 7: "Rudder",
        16: "D-pad X", 17: "D-pad Y"}
KEYS = {304: "A", 305: "B", 307: "X", 308: "Y", 310: "LB", 311: "RB", 312: "LT",
        313: "RT", 314: "View", 315: "Menu", 316: "Home", 317: "L3", 318: "R3",
        544: "D-pad Up", 545: "D-pad Down", 546: "D-pad Left", 547: "D-pad Right"}
# The legacy Bluetooth Xbox descriptor uses sequential buttons and KEY_MENU for Home.
BT_XBOX_KEYS = {139: "Home", 304: "A", 305: "B", 306: "X", 307: "Y", 308: "LB", 309: "RB",
                310: "View", 311: "Menu", 312: "L3", 313: "R3"}
# hid-nintendo reports the north and west face positions, opposite xpad's X/Y codes.
SWITCH_KEYS = {**KEYS, 307: "Y", 308: "X", 309: "Capture"}
EVENT = struct.Struct("@llHHi")
AXIS_INFO = struct.Struct("=6i")


def axis_info(fd, code):
    data = bytearray(AXIS_INFO.size)
    fcntl.ioctl(fd, 0x80004500 | AXIS_INFO.size << 16 | (0x40 + code), data, True)
    return AXIS_INFO.unpack(data)


def key_bits(fd, request):
    data = bytearray(96)
    fcntl.ioctl(fd, 0x80004500 | len(data) << 16 | request, data, True)
    return data


def key_is_set(bits, code):
    return bool(bits[code // 8] & (1 << (code % 8)))


def xbox_button_names(capabilities):
    legacy = all(key_is_set(capabilities, code) for code in (306, 309, 310, 311))
    canonical = any(key_is_set(capabilities, code) for code in (314, 315))
    return BT_XBOX_KEYS if legacy and not canonical else KEYS


@dataclass(frozen=True)
class BluetoothPad:
    gamepad: Path
    mode: str
    motion: Path | None = None

    @property
    def connection_label(self):
        return "Bluetooth Switch" if self.mode == "switch" else "Bluetooth Xbox"

    @property
    def product(self):
        return "Pro Controller" if self.mode == "switch" else "Xbox Wireless Controller"


def discover_bluetooth_pads(root=Path("/sys/class/input")):
    gamepads, sensors = {}, {}
    identities = {("0005", "057e", "2009"): "switch", ("0005", "045e", "02e0"): "xbox"}
    for event in sorted(root.glob("event*")):
        device = event / "device"
        try:
            ids = tuple((device / "id" / key).read_text().strip()
                        for key in ("bustype", "vendor", "product"))
            mode = identities.get(ids)
            if mode is None:
                continue
            parent = (device / "device").resolve(strict=True)
            properties = int((device / "properties").read_text(), 16)
            axes = int((device / "capabilities/abs").read_text().replace(" ", ""), 16)
        except (OSError, ValueError):
            continue
        if mode == "switch" and properties & (1 << 6):  # INPUT_PROP_ACCELEROMETER
            sensors[parent] = Path("/dev/input", event.name)
        elif not properties & (1 << 6) and axes & 3 == 3:  # ABS_X and ABS_Y
            gamepads[parent] = Path("/dev/input", event.name), mode
    return [BluetoothPad(path, mode, sensors.get(parent)) for parent, (path, mode) in gamepads.items()]


class SwitchMotion:
    """Read the six raw axes from the hid-nintendo motion input node."""

    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        try:
            info = [axis_info(self.fd, code) for code in range(6)]
            self.axes = [axis[0] for axis in info]
            self.resolution = [axis[-1] for axis in info]
            if any(value <= 0 for value in self.resolution):
                raise DeviceError("The motion driver did not report the axis resolution.")
        except (OSError, DeviceError):
            self.close()
            raise
        self.filtered = None
        self.next_readout = 0

    def sample(self):
        try:
            data = os.read(self.fd, EVENT.size * 256)
        except BlockingIOError:
            return None
        if not data:
            raise DeviceError("The controller's motion sensor disconnected.")
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            if kind == 3 and 0 <= code < len(self.axes):  # EV_ABS, ABS_X through ABS_RZ
                self.axes[code] = value
        return tuple(self.axes)

    def readout(self, now):
        axes = self.sample()
        if axes is None or now < self.next_readout:
            return None
        self.next_readout = now + .1
        values = tuple(value / scale for value, scale in zip(axes, self.resolution))
        self.filtered = (values if self.filtered is None else
                         tuple((previous + value) / 2 for previous, value in zip(self.filtered, values)))
        # Treat resting jitter as zero in the display. Games read the original input independently.
        accel = "   ".join(f"{round(value, 2) or 0.0:.2f}" for value in self.filtered[:3])
        gyro = "   ".join(f"{(0.0 if abs(value) < .5 else value):.1f}" for value in self.filtered[3:])
        return f"Gyro (°/s)    {gyro}\nAccelerometer (g)    {accel}"

    def close(self):
        os.close(self.fd)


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
    if isinstance(device, BluetoothPad):
        yield device.gamepad
        return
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
        self.keys = SWITCH_KEYS if isinstance(device, BluetoothPad) and device.mode == "switch" else KEYS
        self.initial = []
        for path in candidates:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            self.fd = fd
            for code, name in AXES.items():
                try:
                    value, minimum, maximum, *_ = axis_info(fd, code)
                except OSError:
                    continue
                if maximum > minimum:
                    self.axes[code] = minimum, maximum
                    self.initial.append(("axis", name, self.axis_value(code, value)))
            if 0 in self.axes and 1 in self.axes:
                if isinstance(device, BluetoothPad) and device.mode == "xbox":
                    with suppress(OSError):
                        self.keys = xbox_button_names(key_bits(fd, 0x21))  # EVIOCGBIT(EV_KEY)
                try:
                    keys = key_bits(fd, 0x18)  # EVIOCGKEY
                except OSError:
                    pass
                else:
                    self.initial.extend(("button", name, key_is_set(keys, code)) for code, name in self.keys.items())
                return
            self.close()
            self.axes.clear()
            self.initial.clear()
        raise DeviceError("Cannot open the controller's evdev axes. Check the connection and input permissions.")

    def axis_value(self, code, value):
        minimum, maximum = self.axes[code]
        value = max(minimum, min(maximum, value))
        if code in (0, 1, 3, 4):
            # The integer midpoint is the nominal center on signed and unsigned stick axes.
            center = int((minimum + maximum) / 2)
            if minimum < center < maximum:
                span = center - minimum if value < center else maximum - center
                return 0.5 + (value - center) / (2 * span)
        return (value - minimum) / (maximum - minimum)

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
                events.append(("button", self.keys.get(code, f"Button {code}"), value))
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
