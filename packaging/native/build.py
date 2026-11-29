# SPDX-License-Identifier: GPL-3.0-only
"""Build Debian and Fedora-style packages from the same installed files."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from stage import install, stage


def build_deb(source, output, version, work):
    root = work / "deb"
    stage(source, root)
    notice = root / "usr/share/doc/flydigi-linux/copyright"
    notice.write_text(
        "Flydigi-Linux is licensed under GPL-3.0-only.\n\n"
        + (source / "LICENSE").read_text()
    )
    installed_size = (sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) + 1023) // 1024
    control = root / "DEBIAN"
    control.mkdir()
    (control / "control").write_text(f"""Package: flydigi-linux
Version: {version}
Section: utils
Priority: optional
Architecture: all
Maintainer: Flydigi-Linux maintainers <AksharLeo@users.noreply.github.com>
Installed-Size: {installed_size}
Depends: python3 (>= 3.11), python3-gi, python3-gi-cairo, python3-cairo, python3-evdev, gir1.2-gtk-4.0 (>= 4.8), libusb-1.0-0, udev
Conflicts: flydigi-config
Replaces: flydigi-config
Provides: flydigi-config (= {version})
Homepage: https://github.com/AksharLeo/Flydigi-Linux
Description: Flydigi controller configuration for Linux
 Configure profiles, button assignments, gyro and vibration for the Flydigi
 Direwolf 4 over a USB cable or the 2.4 GHz receiver in XInput mode.
""")
    for hook in ("postinst", "postrm"):
        install(source / "packaging/native/reload-udev", control / hook, 0o755)
    subprocess.run(["dpkg-deb", "--root-owner-group", "--build", root,
                    output / f"flydigi-linux_{version}_all.deb"], check=True)


def build_rpm(source, output, version, work):
    top = work / "rpmbuild"
    subprocess.run([
        "rpmbuild", "--nodeps", "--define", f"_topdir {top}", "--define", f"project_root {source}",
        "--define", f"release_version {version}", "-bb", source / "packaging/native/flydigi-linux.spec",
    ], check=True)
    rpm, = (top / "RPMS/noarch").glob("*.rpm")
    shutil.copy2(rpm, output / rpm.name)


if __name__ == "__main__":
    source, output = map(Path, sys.argv[1:3])
    version = sys.argv[3]
    with TemporaryDirectory(prefix="flydigi-native-") as directory:
        work = Path(directory)
        build_deb(source, output, version, work)
        build_rpm(source, output, version, work)
