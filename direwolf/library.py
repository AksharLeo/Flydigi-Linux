# SPDX-License-Identifier: GPL-3.0-only
"""Atomic profile exports and local backups."""

import fcntl
import logging
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from stat import S_ISREG
from tempfile import NamedTemporaryFile
from uuid import uuid4

BACKUP_NAME = re.compile(r"\d{8}T\d{6}Z-slot([1-4])-[0-9a-f]{8}\.bin")
BACKUP_LIMIT = 5


def backup_directory():
    state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state")
    return state / "direwolf-station" / "backups"


def backup_files():
    try:
        paths = list(backup_directory().iterdir())
    except FileNotFoundError:
        return []
    ordered = []
    for path in paths:
        if not BACKUP_NAME.fullmatch(path.name):
            continue
        try:
            details = path.lstat()
        except FileNotFoundError:
            continue
        if S_ISREG(details.st_mode):
            stamp = path.name.split("-slot", 1)[0]
            ordered.append((stamp, details.st_mtime_ns, path))
    return [path for _, _, path in sorted(ordered, reverse=True)]


@contextmanager
def backup_lock():
    folder = backup_directory()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield folder


def backup_is_pinned(path):
    return path.with_suffix(".pin").exists()


def require_backup(path, folder):
    if path.parent != folder or not BACKUP_NAME.fullmatch(path.name):
        raise ValueError("Choose a profile backup from the backup directory.")
    if not S_ISREG(path.lstat().st_mode):
        raise ValueError("Choose a regular profile backup file.")


def prune_backups(slot, newest=None):
    unpinned = [
        path for path in backup_files()
        if int(BACKUP_NAME.fullmatch(path.name)[1]) == slot
        and path != newest and not backup_is_pinned(path)
    ]
    limit = BACKUP_LIMIT - (newest is not None)
    for path in unpinned[limit:]:
        path.unlink(missing_ok=True)


def set_backup_pinned(path, pinned):
    with backup_lock() as folder:
        require_backup(path, folder)
        marker = path.with_suffix(".pin")
        if pinned:
            write_profile(marker, b"")
        else:
            marker.unlink(missing_ok=True)
            prune_backups(int(BACKUP_NAME.fullmatch(path.name)[1]))
        return path.is_file()


def delete_backup(path):
    with backup_lock() as folder:
        require_backup(path, folder)
        path.unlink()
        path.with_suffix(".pin").unlink(missing_ok=True)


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
    with backup_lock() as folder:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path = folder / f"{stamp}-slot{slot + 1}-{uuid4().hex[:8]}.bin"
        write_profile(path, data)
        try:
            prune_backups(slot + 1, newest=path)
        except OSError:
            logging.getLogger(__name__).warning("Could not prune old profile backups", exc_info=True)
        return path
