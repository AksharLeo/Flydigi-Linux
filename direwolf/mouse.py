# SPDX-License-Identifier: GPL-3.0-only
"""Discover the Direwolf 4's native DInput relative mouse interface."""

from pathlib import Path


def native_mice(root=Path("/sys/class/input")):
    paths = []
    for event in sorted(root.glob("event*")):
        device = event / "device"
        try:
            vendor = (device / "id/vendor").read_text().strip().lower()
            product = (device / "id/product").read_text().strip().lower()
            name = (device / "name").read_text().casefold()
            relative_axes = int((device / "capabilities/rel").read_text().split()[-1], 16)
            if vendor == "04b4" and product == "2412" and "direwolf 4" in name and relative_axes & 3 == 3:
                paths.append(Path("/dev/input", event.name))
        except (OSError, ValueError, IndexError):
            continue
    return paths
