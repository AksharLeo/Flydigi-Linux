# SPDX-License-Identifier: GPL-3.0-only
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        adwaita-icon-theme gir1.2-gtk-4.0 libgdk-pixbuf2.0-bin librsvg2-common libusb-1.0-0 \
        python3 python3-cairo python3-evdev python3-gi python3-gi-cairo \
    && rm -rf /var/lib/apt/lists/*

ENTRYPOINT ["/usr/bin/python3", "/src/packaging/appimage/stage.py", "/src", "/out"]
