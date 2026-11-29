# SPDX-License-Identifier: GPL-3.0-only
"""Public entry point for Flydigi-Linux."""

from direwolf.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(prog="flydigi_config"))
