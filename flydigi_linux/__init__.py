# SPDX-License-Identifier: GPL-3.0-only
"""Flydigi-Linux."""

import re
from pathlib import Path

APP_NAME = "Flydigi-Linux"
VERSION_PATTERN = re.compile(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", re.ASCII)

try:
    stored_version = Path(__file__).with_name("_version").read_text().strip()
except (OSError, UnicodeError):
    stored_version = ""
APP_VERSION = stored_version if VERSION_PATTERN.fullmatch(stored_version) else None
