# SPDX-License-Identifier: GPL-3.0-only
"""Byte-preserving edits for the Direwolf 4's 840-byte v3.1 profile."""

from dataclasses import dataclass
from struct import pack, unpack_from

from .usb import DeviceError

# Space Station 4.2.0.9 ships the same profile settings for these four FP4 SKUs.
FACTORY_PROFILE_MODELS = frozenset((132, 146, 147, 148))

BUTTONS = {
    0: "D-pad up", 1: "D-pad right", 2: "D-pad down", 3: "D-pad left",
    4: "A", 5: "B", 6: "View", 7: "X", 8: "Y", 9: "Menu",
    10: "LB", 11: "RB", 12: "LT", 13: "RT", 14: "Left stick click",
    15: "Right stick click", 18: "M1", 19: "M2",
}
STICK_DIRECTIONS = dict(enumerate((
    "Center", "Up", "Up-right", "Right", "Down-right", "Down", "Down-left", "Left", "Up-left"
), start=160))


@dataclass(frozen=True)
class Action:
    at_ms: int
    key: int
    event: int


@dataclass(frozen=True)
class Macro:
    button: int
    mode: int
    actions: tuple
    interval_ms: int | None = None


def rescale_trigger_window(curve, start, end):
    """Preserve the relative X positions when adjusting a trigger's travel limits."""
    if not 0 <= start < end <= 255:
        raise ValueError("Full output must come after the dead zone.")
    old_start, x1, y1, x2, y2, old_end = curve

    def scale(value):
        if old_end <= old_start:
            return start
        ratio = max(0.0, min(1.0, (value-old_start)/(old_end-old_start)))
        return round(start + ratio*(end-start))

    return start, scale(x1), y1, scale(x2), y2, end


class Profile:
    def __init__(self, raw):
        if len(raw) != 840 or raw[:3] != b"\x01\x03\x54":
            raise DeviceError("This profile does not use the supported 840-byte Direwolf 4 layout.")
        self.data = bytearray(raw)

    @property
    def title(self):
        return bytes(self.data[770:790]).decode("utf-16le", errors="replace").rstrip("\0\uffff")

    @title.setter
    def title(self, value):
        encoded = value.encode("utf-16le")
        if len(encoded) > 20:
            raise ValueError("Profile names can use at most 10 UTF-16 units.")
        if not value.strip() or "\0" in value:
            raise ValueError("Enter a nonempty profile name.")
        self.data[770:790] = encoded.ljust(20, b"\0")

    def restore_defaults(self, model):
        """Restore Space Station's preset fields without replacing the profile's identity."""
        if model not in FACTORY_PROFILE_MODELS:
            raise DeviceError(f"No verified factory profile preset for controller model {model}.")

        self.data[3:13] = bytes((32, 4, 40, 160, 0, 0, 255, 0, 0, 0))
        self.data[13:109] = bytes((255, 0, 0)) * 32
        self.data[109:123] = bytes((0, 0, 63, 63, 127, 127, 127)) * 2
        self.data[123:137] = bytes((0, 0, 0, 0, 255, 255, 255)) * 2
        self.data[137:145] = bytes((0, 12, 0, 8, 25, 25, 0, 0))
        self.data[145:154] = bytes((0, 0, 60, 255, 50, 0, 80, 255, 50))

        trigger_motor_presets = bytes((1, 30, 80, 5, 1, 50, 0, 255, 40, 120, 5, 0, 50, 0))
        self.data[154:183] = bytes((1,)) + trigger_motor_presets * 2
        self.data[183:185] = bytes(2)
        self.data[185:225] = (bytes((0, 0, 10, 10)) + bytes(16)) * 2
        self.data[230:768] = bytes(6) + bytes((255,)) * 532

        stick_response = bytes((0, 50, 62, 75, 87, 100, 112, 125, 137, 150, 0, 0))
        self.data[790:814] = stick_response * 2
        self.data[820:825] = bytes((3,)) * 5
        self.data[830:836] = bytes((0, 63, 63, 127, 127, 127))

    def binding(self, source):
        offset = 13 + 3 * source
        return tuple(self.data[offset:offset + 3])

    def set_binding(self, source, target, mode, rate):
        if source not in BUTTONS or target not in {*range(16), 255}:
            raise ValueError("Choose a supported controller button.")
        if self.binding(source)[0] == 32:
            raise DeviceError("Remove the macro from this button before remapping it.")
        if mode not in (0, 1, 2) or not 0 <= rate <= 30 or (mode and not rate):
            raise ValueError("Turbo needs a mode and a rate from 1 to 30.")
        if mode and target == 255:
            if source >= 16:
                raise ValueError("Assign an output button before adding turbo to a rear button.")
            target = source
        offset = 13 + 3 * source
        self.data[offset:offset + 3] = bytes((target, mode, rate if mode else 0))

    def set_stick(self, side, curve, center, x1, y1, x2, y2, edge, circular):
        if side not in (0, 1) or curve not in range(4):
            raise ValueError("Unknown stick or curve type.")
        if not 0 <= center < 100 - edge <= 100 or not 0 <= x1 <= x2 <= 127:
            raise ValueError("Stick dead zones must leave travel and input points must be ordered.")
        if not 0 <= y1 <= 127 or not 0 <= y2 <= 127:
            raise ValueError("Stick output points must be within 0–127.")
        offset = 109 + side * 7
        extra = 790 + side * 12
        points_bytes = bytes((curve, center, x1, y1, x2, y2))
        shape = int(circular)
        if (self.data[extra + 10] != shape and self.data[extra + 11] == edge
                and self.data[offset:offset + 6] == points_bytes):
            # Changing only the output shape must preserve the firmware's sampled curve.
            self.data[extra + 10] = shape
            return
        self.data[offset:offset + 7] = points_bytes + b"\x7f"
        span = 100 - center - edge
        points = [(center, 0), (center + span*x1/127, 100*y1/127),
                  (center + span*x2/127, 100*y2/127), (100-edge, 100)]
        def output(x):
            if x >= points[-1][0]:
                return 100
            for (ax, ay), (bx, by) in zip(points, points[1:]):
                if x < bx and bx > ax:
                    return ay + (by-ay)*(x-ax)/(bx-ax)
            return 0
        samples = [50 + max(-50, min(100, int(output(i*12.5)))) for i in range(9)]
        self.data[extra:extra + 12] = bytes((curve, *samples, shape, edge))

    def macros(self):
        area = self.data[230:768]
        count = area[0]
        if count > 5:
            raise DeviceError("This profile has an unrecognized macro header.")
        result = []
        next_start = 6
        for index in range(count):
            start = 6 + area[index + 1] * 4
            if start < next_start or start + 4 > len(area):
                raise DeviceError("This profile has an invalid macro offset.")
            button, length, mode = unpack_from("<BHB", area, start)
            next_start = start + 4 + length * 4
            if next_start > len(area) or length > 64:
                raise DeviceError("This profile has an invalid macro length.")
            steps = tuple(Action(t * 10, key, event) for t, key, event in (
                unpack_from("<HBB", area, p) for p in range(start + 4, next_start, 4)
            ))
            interval = self.data[820 + index]
            result.append(Macro(button, mode, steps, interval * 10 if interval != 255 else None))
        return result

    def replace_macro(self, button, replacement):
        if button not in BUTTONS:
            raise ValueError("Choose a supported macro button.")
        existing = self.macros()
        index = next((i for i, item in enumerate(existing) if item.button == button), len(existing))
        intervals = list(self.data[820:825])
        if replacement is None:
            if index == len(existing):
                return
            existing.pop(index)
            intervals.pop(index)
            intervals.append(3)
        else:
            if replacement.button != button or replacement.mode not in (1, 2, 3):
                raise ValueError("Choose a valid macro button and playback mode.")
            if not 1 <= len(replacement.actions) <= 64:
                raise ValueError("A macro needs 1 to 64 actions.")
            interval = replacement.interval_ms
            if interval is not None:
                if not 0 <= interval <= 2540 or interval % 10:
                    raise ValueError("Use a repeat interval from 0 to 2540 ms in 10 ms steps.")
                if index < len(intervals):
                    intervals[index] = interval // 10
            existing[index:index + 1] = [replacement]

        if len(existing) > 5:
            raise ValueError("This profile has room for up to five macros.")
        header = bytearray((len(existing), 0, 0, 0, 0, 0))
        body = bytearray()
        for i, macro in enumerate(existing):
            header[1 + i] = len(body) // 4
            body.extend(pack("<BHB", macro.button, len(macro.actions), macro.mode))
            previous = 0
            for action in macro.actions:
                if not previous <= action.at_ms <= 655350 or action.at_ms % 10:
                    raise ValueError("Use increasing timestamps in 10 ms steps, up to 655350 ms.")
                if action.event in (0, 1, 5) and action.key not in range(16):
                    raise ValueError("A button action needs an ordinary gamepad button.")
                if action.event in (2, 3) and action.key not in STICK_DIRECTIONS:
                    raise ValueError("A stick action needs a stick direction.")
                if action.event not in (0, 1, 2, 3, 5):
                    raise ValueError("A macro contains an unknown action type.")
                body.extend(pack("<HBB", action.at_ms // 10, action.key, action.event))
                previous = action.at_ms
        if len(header) + len(body) > 538:
            raise ValueError("The macro sequences exceed the profile's available space.")
        self.data[230:768] = (bytes(header) + body).ljust(538, b"\xff")
        self.data[820:825] = bytes(intervals)
        offset = 13 + 3 * button
        self.data[offset:offset + 3] = bytes((255 if replacement is None else 32, 0, 0))


def sample_profile():
    data = bytearray(840)
    data[:3] = b"\x01\x03\x54"
    data[13:109] = b"\xff\0\0" * 32
    data[109:123] = bytes((0, 0, 64, 64, 127, 127, 127)) * 2
    data[123:137] = bytes((0, 0, 0, 0, 255, 255, 255)) * 2
    data[137:145] = bytes((0, 12, 1, 8, 25, 25, 0, 255))
    data[145:154] = bytes((0, 0, 0, 255, 50, 0, 0, 255, 50))
    data[790:814] = bytes((0, 50, 62, 75, 87, 100, 112, 125, 137, 150, 1, 0)) * 2
    data[830:836] = bytes((0, 63, 63, 127, 127, 127))
    data[820:825] = bytes((3,)) * 5
    profile = Profile(data)
    profile.title = "General"
    profile.set_binding(18, 4, 0, 0)
    profile.set_binding(19, 5, 0, 0)
    return profile
