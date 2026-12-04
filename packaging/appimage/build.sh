#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu

version=${1:?Usage: sh packaging/appimage/build.sh VERSION [OUTPUT_DIR]}
case "$version" in
    ''|*[!0-9.]*|.*|*.) printf 'Expected a numeric version such as 0.1.0.\n' >&2; exit 2 ;;
esac
if [ "$(uname -m)" != x86_64 ]; then
    printf 'This build targets x86_64 Linux.\n' >&2
    exit 2
fi

src=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
out=${2:-"$src/dist"}
mkdir -p "$out"
out=$(CDPATH= cd -- "$out" && pwd)
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT

tool="$stage/appimagetool-x86_64.AppImage"
curl -fsSL --retry 2 -o "$tool" \
    https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
printf '%s  %s\n' ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 "$tool" | sha256sum -c -
chmod +x "$tool"
head -c "$("$tool" --appimage-offset)" "$tool" > "$stage/runtime-x86_64"

docker build -t flydigi-linux-appimage:bookworm "$src/packaging/appimage"
docker run --rm --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$src,target=/src,readonly" \
    --mount "type=bind,source=$stage,target=/out" flydigi-linux-appimage:bookworm
printf '%s\n' "$version" > "$stage/Flydigi-Linux.AppDir/usr/share/flydigi-linux/flydigi_linux/_version"

artifact="Flydigi-Linux-$version-x86_64.AppImage"
archive="Flydigi-Linux-$version-x86_64.tar.gz"
ARCH=x86_64 VERSION="$version" APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream \
    --runtime-file "$stage/runtime-x86_64" "$stage/Flydigi-Linux.AppDir" "$out/$artifact"
tar -C "$stage" --owner=0 --group=0 --numeric-owner \
    --transform "s/^Flydigi-Linux\.AppDir/Flydigi-Linux-$version-x86_64/" \
    -czf "$out/$archive" Flydigi-Linux.AppDir
cp "$src/udev/70-direwolf-station.rules" "$out/"
