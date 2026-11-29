#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
set -eu

version=${1:?Usage: sh packaging/build-release.sh VERSION [OUTPUT_DIR]}
src=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
out=${2:-"$src/dist"}
mkdir -p "$out"
out=$(CDPATH= cd -- "$out" && pwd)

sh "$src/packaging/appimage/build.sh" "$version" "$out"
sh "$src/packaging/native/build.sh" "$version" "$out"
