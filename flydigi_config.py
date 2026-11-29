# SPDX-License-Identifier: GPL-3.0-only
"""Compatibility entry point for the former module name."""

from flydigi_linux import APP_NAME
from flydigi_linux.__main__ import main

__all__ = ["APP_NAME"]

if __name__ == "__main__":
    raise SystemExit(main(prog="flydigi_config"))
