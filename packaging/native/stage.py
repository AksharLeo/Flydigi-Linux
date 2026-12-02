# SPDX-License-Identifier: GPL-3.0-only
"""Install the architecture-independent application files into a package root."""

import shutil
import sys
from pathlib import Path


def install(source, destination, mode=0o644):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    destination.chmod(mode)


def stage(source, root):
    share = root / "usr/share"
    for package in ("direwolf", "flydigi_linux"):
        for module in (source / package).glob("*.py"):
            install(module, share / "flydigi-linux" / package / module.name)
    install(source / "packaging/native/flydigi-linux", root / "usr/bin/flydigi-linux", 0o755)
    assets = source / "packaging/appimage"
    desktop = share / "applications/org.flydigiconfig.FlydigiConfig.desktop"
    desktop.parent.mkdir(parents=True, exist_ok=True)
    desktop.write_text((assets / "flydigi-linux.desktop").read_text().replace("Exec=AppRun", "Exec=flydigi-linux"))
    install(assets / "flydigi-linux.svg", share / "icons/hicolor/scalable/apps/flydigi-linux.svg")
    for name in ("README.md", "CREDITS.md", "CONTRIBUTING.md", "RESEARCH.md", "LICENSE",
                 "docs/FIRMWARE.md", "docs/USER-GUIDE.md"):
        install(source / name, share / "doc/flydigi-linux" / name)
    rule = "70-direwolf-station.rules"
    install(source / "udev" / rule, root / "usr/lib/udev/rules.d" / rule)


if __name__ == "__main__":
    stage(*map(Path, sys.argv[1:]))
