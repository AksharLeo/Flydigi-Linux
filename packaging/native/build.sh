#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu

version=${1:?Usage: sh packaging/native/build.sh VERSION [OUTPUT_DIR]}
case "$version" in
    ''|*[!0-9.]*|.*|*.) printf 'Expected a numeric version such as 0.1.1.\n' >&2; exit 2 ;;
esac

src=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
out=${2:-"$src/dist"}
mkdir -p "$out"
out=$(CDPATH= cd -- "$out" && pwd)

docker build -t flydigi-linux-native:bookworm "$src/packaging/native"
docker run --rm --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$src,target=/src,readonly" \
    --mount "type=bind,source=$out,target=/out" flydigi-linux-native:bookworm "$version"
