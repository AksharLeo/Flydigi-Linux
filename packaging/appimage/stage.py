# SPDX-License-Identifier: GPL-3.0-only
"""Stage the app and its Debian 12 runtime inside a relocatable AppDir."""

import re
import shutil
import subprocess
import sys
from pathlib import Path

ARCH_LIB = Path("/usr/lib/x86_64-linux-gnu")
SYSTEM_LIBS = {
    "ld-linux-x86-64.so.2", "libc.so.6", "libdl.so.2", "libm.so.6", "libmvec.so.1",
    "libpthread.so.0", "librt.so.1", "libresolv.so.2", "libutil.so.1",
}


def copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    else:
        shutil.copy2(source, target)


def linked_libraries(roots):
    libraries = set()
    for root in roots:
        info = subprocess.check_output(["ldd", root], text=True)
        if "=> not found" in info:
            raise RuntimeError(f"Unresolved runtime dependency for {root}:\n{info}")
        for location in re.findall(r"=> (/\S+)|^\s*(/\S+)\s+\(", info, re.MULTILINE):
            file = Path(location[0] or location[1])
            if file.name not in SYSTEM_LIBS:
                libraries.add(file)
    return libraries


def stage(source, appdir):
    lib = appdir / ARCH_LIB.relative_to("/")
    data = appdir / "usr/share"
    app = data / "flydigi-linux"
    packaging = source / "packaging/appimage"
    appdir.mkdir()
    for name in ("AppRun", "flydigi-linux.desktop", "flydigi-linux.svg"):
        copy(packaging / name, appdir / name)
    (appdir / "AppRun").chmod(0o755)
    (appdir / ".DirIcon").symlink_to("flydigi-linux.svg")

    for package in ("direwolf", "flydigi_linux", "udev"):
        copy(source / package, app / package)
    for file in ("README.md", "CREDITS.md", "CONTRIBUTING.md", "RESEARCH.md", "LICENSE", "docs"):
        copy(source / file, app / file)

    python = Path("/usr/bin/python3.11")
    stdlib = Path("/usr/lib/python3.11")
    modules = Path("/usr/lib/python3/dist-packages")
    roots = [python, ARCH_LIB / "libgtk-4.so.1", ARCH_LIB / "libusb-1.0.so.0"]
    copy(python, appdir / "usr/bin/python3.11")
    copy(stdlib, appdir / "usr/lib/python3.11")
    roots.extend(stdlib.glob("lib-dynload/*.so"))
    for name in ("gi", "cairo", "evdev"):
        package = modules / name
        copy(package, appdir / "usr/lib/python3/dist-packages" / name)
        roots.extend(package.rglob("*.so"))

    copy(ARCH_LIB / "girepository-1.0", lib / "girepository-1.0")
    copy(Path("/usr/share/glib-2.0/schemas"), data / "glib-2.0/schemas")
    copy(Path("/etc/fonts"), appdir / "etc/fonts")
    # Keep user font directories without importing rules for a newer host Fontconfig.
    (appdir / "etc/fonts/conf.d/50-user.conf").unlink(missing_ok=True)
    copy(Path("/usr/share/fonts/truetype/dejavu"), data / "fonts/dejavu")
    font_config = appdir / "etc/fonts/fonts.conf"
    font_config.write_text(font_config.read_text().replace(
        "<dir>/usr/share/fonts</dir>",
        '<dir prefix="relative">../../usr/share/fonts</dir>\n\t<dir>/usr/share/fonts</dir>',
    ))
    for theme in ("Adwaita", "hicolor"):
        copy(Path("/usr/share/icons") / theme, data / "icons" / theme)

    pixbuf = ARCH_LIB / "gdk-pixbuf-2.0/2.10.0"
    loader_dir = pixbuf.relative_to(ARCH_LIB) / "loaders"
    loaders = sorted((pixbuf / "loaders").glob("*.so"))
    query = ARCH_LIB / "gdk-pixbuf-2.0/gdk-pixbuf-query-loaders"
    cache = subprocess.check_output([query, *loaders], text=True)
    (lib / "loaders.cache.in").write_text(cache.replace(str(ARCH_LIB), f"@APPDIR@{ARCH_LIB}"))
    for loader in loaders:
        copy(loader, lib / loader_dir / loader.name)
    roots.extend(loaders)
    runtime = {ARCH_LIB / "libgtk-4.so.1", ARCH_LIB / "libusb-1.0.so.0"}
    for library in sorted(linked_libraries(roots) | runtime):
        copy(library, lib / library.name)

    licenses = data / "licenses"
    copy(packaging / "APPIMAGE-RUNTIME-LICENSE.txt", licenses / "AppImage-runtime/LICENSE")
    for notice in Path("/usr/share/doc").glob("*/copyright"):
        if notice.is_file():
            copy(notice, licenses / notice.parent.name / "copyright")
    copy(Path("/usr/share/common-licenses"), licenses / "common-licenses")
    with (licenses / "debian-build-packages.tsv").open("w") as manifest:
        subprocess.run(["dpkg-query", "-W", "-f",
                        "${binary:Package}\t${Version}\t${source:Package}\t${source:Version}\n"],
                       stdout=manifest, check=True)


if __name__ == "__main__":
    source, output = map(Path, sys.argv[1:])
    stage(source, output / "Flydigi-Linux.AppDir")
