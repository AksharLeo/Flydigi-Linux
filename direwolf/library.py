# SPDX-License-Identifier: GPL-3.0-only
"""Atomic profile exports and local backups."""

import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import uuid4

BACKUP_NAME = re.compile(r"\d{8}T\d{6}Z-slot[1-4]-[0-9a-f]{8}\.bin")


def backup_directory():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "direwolf-station" / "backups"


def backup_files():
    try:
        return sorted(
            (path for path in backup_directory().iterdir()
             if BACKUP_NAME.fullmatch(path.name) and not path.is_symlink() and path.is_file()),
            reverse=True,
        )
    except FileNotFoundError:
        return []


def write_profile(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        try:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
            os.replace(temporary.name, path)
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
        finally:
            Path(temporary.name).unlink(missing_ok=True)
    return path


def save_backup(slot, data):
    folder = backup_directory()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = folder / f"{stamp}-slot{slot + 1}-{uuid4().hex[:8]}.bin"
    return write_profile(path, data)
