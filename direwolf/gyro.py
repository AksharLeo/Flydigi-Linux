# SPDX-License-Identifier: GPL-3.0-only
"""Relay XInput reports to Linux and optionally drive a gyro mouse."""

from contextlib import nullcontext
from dataclasses import dataclass
from math import copysign, hypot, trunc
from struct import unpack_from
from time import monotonic

from .profile import BUTTONS
from .protocol import Controller
from .usb import DeviceError, USB

# XInput bits ordered by physical button ID, followed by the Flydigi
# pre-remapping button bits. LT and RT also have analog values.
XBOX_BITS = (0, 3, 1, 2, 12, 13, 5, 14, 15, 4, 8, 9, None, None, 6, 7)
RAW_BUTTONS = {key: (17, bit) for bit, key in enumerate((0, 1, 2, 3, 4, 5, 6, 7))}
RAW_BUTTONS.update({key: (18, bit) for bit, key in enumerate((8, 9, 10, 11, 12, 13, 14, 15))})
RAW_BUTTONS.update({18: (19, 2), 19: (19, 3)})
GAMEPAD_KEYS = {4: 304, 5: 305, 7: 307, 8: 308, 10: 310, 11: 311,
                6: 314, 9: 315, 14: 317, 15: 318}
GAMEPAD_AXES = ((0, -32768, 32767), (1, -32768, 32767), (2, 0, 255),
                (3, -32768, 32767), (4, -32768, 32767), (5, 0, 255),
                (16, -1, 1), (17, -1, 1))


def signed12(value):
    return value - 4096 if value & 2048 else value


@dataclass(frozen=True)
class XInputReport:
    buttons: int
    left_trigger: int
    right_trigger: int
    sticks: tuple
    yaw: int
    pitch: int
    raw_buttons: bytes

    def pressed(self, key):
        if key == 12:
            return self.left_trigger >= 24 or bool(self.raw_buttons[1] & 16)
        if key == 13:
            return self.right_trigger >= 24 or bool(self.raw_buttons[1] & 32)
        if key in RAW_BUTTONS:
            offset, bit = RAW_BUTTONS[key]
            if self.raw_buttons[offset - 17] & (1 << bit):
                return True
        if 0 <= key < len(XBOX_BITS) and XBOX_BITS[key] is not None:
            return bool(self.buttons & (1 << XBOX_BITS[key]))
        return False

    def gamepad_state(self):
        lx, ly, rx, ry = self.sticks
        axes = (lx, ~ly, self.left_trigger, rx, ~ry, self.right_trigger,
                int(bool(self.buttons & 8)) - int(bool(self.buttons & 4)),
                int(bool(self.buttons & 2)) - int(bool(self.buttons & 1)))
        state = {(3, axis[0]): value for axis, value in zip(GAMEPAD_AXES, axes)}
        state.update({(1, code): int(bool(self.buttons & (1 << XBOX_BITS[key])))
                      for key, code in GAMEPAD_KEYS.items()})
        state[1, 316] = int(bool(self.buttons & (1 << 10)))
        return state


def decode_xinput(data):
    if len(data) != 32 or data[:2] != b"\x00\x14":
        return None
    buttons, lt, rt, *sticks = unpack_from("<HBB4h", data, 2)
    high = data[16]
    yaw = signed12(data[14] | ((high & 0xF0) << 4))
    pitch = signed12(data[15] | ((high & 0x0F) << 8))
    return XInputReport(buttons, lt, rt, tuple(sticks), yaw, pitch, bytes(data[17:20]))


class MouseMotion:
    """Integrate shaped angular rate independently of the USB report rate."""

    def __init__(self, profile):
        output, primary, self.hold, self.dead, self.xgain, self.ygain, _, secondary = profile[137:145]
        if output != 3:
            raise DeviceError("Set Gyro output to Mouse in the active slot and save it before starting.")
        self.buttons = tuple(dict.fromkeys(key for key in (primary, secondary) if key in BUTTONS))
        self.xgain /= 25
        self.ygain /= 25
        self.toggled = False
        self.was_pressed = False
        self.last = None
        self.x = self.y = 0.0
        start, x1, y1, x2, y2, end = profile[830:836]
        if not 0 <= start <= x1 <= x2 <= end <= 127 or max(y1, y2) > 127 or start == end:
            start, x1, y1, x2, y2, end = 0, 63, 63, 127, 127, 127
        self.points = ((start/127, 0), (x1/127, y1/127), (x2/127, y2/127), (end/127, 1))

    def shape(self, value):
        magnitude = min(1.0, max(0, value-self.dead)/320)
        if value <= self.dead or magnitude < self.points[0][0]:
            return 0.0
        for (x0, y0), (x1, y1) in zip(self.points, self.points[1:]):
            if x1 > x0 and magnitude < x1:
                return y0 + (y1-y0)*(magnitude-x0)/(x1-x0)
        return 1.0

    def update(self, report, now):
        pressed = any(report.pressed(key) for key in self.buttons)
        if pressed and not self.was_pressed and self.last is not None:
            self.toggled = not self.toggled
        self.was_pressed = pressed
        active = not self.buttons or (pressed if self.hold else self.toggled)
        previous, self.last = self.last, now
        if not active or previous is None or now - previous > .06:
            self.x = self.y = 0.0
            return 0, 0
        magnitude = hypot(report.yaw, report.pitch)
        if not magnitude:
            return 0, 0
        speed = 4100 * self.shape(magnitude)
        dt = min(.02, now-previous)
        self.x += speed * dt * self.xgain * report.yaw / magnitude
        self.y += speed * dt * self.ygain * report.pitch / magnitude
        x, y = trunc(self.x), trunc(self.y)
        self.x -= x
        self.y -= y
        return x, y


class Rumble:
    def __init__(self, gamepad, usb, ecodes):
        self.gamepad, self.usb, self.codes = gamepad, usb, ecodes
        self.effects = {}
        self.end = 0
        self.active = None

    def motors(self, strong=0, weak=0):
        self.usb.write(bytes((0, 8, 0, strong, weak, 0, 0, 0)))

    def poll(self, now):
        e = self.codes
        try:
            for event in self.gamepad.read():
                if event.type == e.EV_UINPUT and event.code == e.UI_FF_UPLOAD:
                    upload = self.gamepad.begin_upload(event.value)
                    try:
                        effect = upload.effect
                        rumble = effect.u.ff_rumble_effect
                        self.effects[effect.id] = (rumble.strong_magnitude >> 8, rumble.weak_magnitude >> 8,
                                                   effect.replay.length / 1000)
                        upload.retval = 0
                    finally:
                        self.gamepad.end_upload(upload)
                elif event.type == e.EV_UINPUT and event.code == e.UI_FF_ERASE:
                    erase = self.gamepad.begin_erase(event.value)
                    try:
                        self.effects.pop(erase.effect_id, None)
                        erase.retval = 0
                    finally:
                        self.gamepad.end_erase(erase)
                elif event.type == e.EV_FF and event.code in self.effects:
                    if event.value > 0:
                        strong, weak, duration = self.effects[event.code]
                        self.motors(strong, weak)
                        self.active = event.code
                        self.end = now + duration*event.value if duration else 0
                    elif self.active == event.code:
                        self.stop()
        except BlockingIOError:
            pass
        if self.end and now >= self.end:
            self.stop()

    def stop(self):
        if self.active is not None:
            self.motors()
            self.active = None
        self.end = 0


def run_gyro_mouse(device, stop, ready, stats=lambda *_: None, paddle_changed=lambda *_: None):
    run_xinput(device, stop, ready, stats, paddle_changed, gyro_mouse=True)


def run_xinput(device, stop, ready, stats, paddle_changed, *, gyro_mouse):
    try:
        from evdev import AbsInfo, UInput, UInputError, ecodes
    except ImportError as error:
        raise DeviceError("Install python-evdev for raw XInput monitoring.") from error

    caps = {
        ecodes.EV_KEY: [*GAMEPAD_KEYS.values(), ecodes.BTN_MODE],
        ecodes.EV_ABS: [(code, AbsInfo(0, low, high, 0, 0, 0)) for code, low, high in GAMEPAD_AXES],
        ecodes.EV_FF: [ecodes.FF_RUMBLE],
    }
    mouse_caps = {ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y], ecodes.EV_KEY: [ecodes.BTN_LEFT]}
    try:
        with UInput(caps, name="Direwolf 4 Gamepad", vendor=0x045E, product=0x028E, version=0x110,
                    phys=f"direwolf-gyro/{device.port}") as gamepad:
            mouse_output = (UInput(mouse_caps, name="Direwolf 4 Gyro Mouse", input_props=[ecodes.INPUT_PROP_POINTER])
                            if gyro_mouse else nullcontext())
            with mouse_output as mouse:
                stream(device, stop, ready, stats, paddle_changed, gamepad, mouse, ecodes)
    except (OSError, UInputError) as error:
        raise DeviceError(f"Could not open raw input or output ({error}). Check access to /dev/uinput and the USB controller.") from error


def stream(device, stop, ready, stats, paddle_changed, gamepad, mouse, ecodes):
    with USB(device) as usb:
        slot, activation, motion = None, "", None
        if mouse is not None:
            controller = Controller(usb)
            controller.identify()
            slot = controller.active_slot()
            motion = MouseMotion(controller.inspect_profile(slot))
            # A retried profile read can finish before its remaining USB replies arrive.
            drain_until = monotonic() + .12
            while not stop.is_set() and monotonic() < drain_until:
                usb.read(10)
            names = " or ".join(BUTTONS[key] for key in motion.buttons)
            activation = ("Hold " if motion.hold else "Toggle with ") + names if names else "Always active"
        if stop.is_set():
            return
        ready(slot, activation)
        rumble = Rumble(gamepad, usb, ecodes)
        previous = {}
        paddles = ()
        count = samples = 0
        last_input = last_stats = monotonic()
        try:
            while not stop.is_set():
                data = usb.read(25)
                now = monotonic()
                rumble.poll(now)
                report = decode_xinput(data)
                if report is None:
                    if now - last_input > 3:
                        raise DeviceError("Controller stopped reporting. Wake it and restart raw input.")
                    continue
                last_input = now
                pressed_paddles = tuple(key for key in (18, 19) if report.pressed(key))
                if pressed_paddles != paddles:
                    paddles = pressed_paddles
                    paddle_changed(paddles)
                updated = report.gamepad_state()
                changed = False
                for (kind, code), value in updated.items():
                    if previous.get((kind, code)) != value:
                        gamepad.write(kind, code, value)
                        changed = True
                if changed:
                    gamepad.syn()
                previous = updated
                if motion:
                    dx, dy = motion.update(report, now)
                    if dx or dy:
                        if dx:
                            mouse.write(ecodes.EV_REL, ecodes.REL_X, dx)
                        if dy:
                            mouse.write(ecodes.EV_REL, ecodes.REL_Y, dy)
                        mouse.syn()
                        count += 1
                samples += 1
                if now - last_stats >= 1:
                    stats(round(samples/(now-last_stats)), count)
                    last_stats, samples, count = now, 0, 0
        finally:
            try:
                rumble.stop()
            except DeviceError:
                pass
