# SPDX-License-Identifier: GPL-3.0-only

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from direwolf.library import (
    BACKUP_LIMIT, backup_directory, backup_files, backup_is_pinned, delete_backup,
    save_backup, set_backup_pinned,
)


class BackupRetentionTest(unittest.TestCase):
    def setUp(self):
        state = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=state))

    def test_new_backup_prunes_only_unpinned_backups_for_its_slot(self):
        folder = backup_directory()
        folder.mkdir(parents=True)
        legacy = folder / "20260101T000000Z-slot1-aaaaaaaa.bin"
        legacy.write_bytes(b"legacy")
        another_slot = save_backup(1, b"another slot")
        pinned = save_backup(0, b"pinned")
        self.assertTrue(set_backup_pinned(pinned, True))

        recent = [save_backup(0, str(index).encode()) for index in range(BACKUP_LIMIT + 1)]

        self.assertEqual(set(backup_files()), {another_slot, pinned, *recent[1:]})
        self.assertFalse(legacy.exists())
        self.assertTrue(backup_is_pinned(pinned))
        self.assertEqual(pinned.read_bytes(), b"pinned")

    def test_unpin_applies_the_limit(self):
        pinned = save_backup(0, b"older")
        set_backup_pinned(pinned, True)
        recent = [save_backup(0, b"newer") for _ in range(BACKUP_LIMIT)]

        self.assertFalse(set_backup_pinned(pinned, False))
        self.assertFalse(pinned.exists())
        self.assertFalse(backup_is_pinned(pinned))
        self.assertEqual(set(backup_files()), set(recent))

    def test_manual_delete_removes_the_pin(self):
        pinned = save_backup(0, b"pinned")
        set_backup_pinned(pinned, True)
        delete_backup(pinned)

        self.assertEqual(backup_files(), [])
        self.assertFalse(backup_is_pinned(pinned))

    def test_concurrent_saves_keep_the_limit(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda index: save_backup(0, bytes([index])), range(15)))

        self.assertEqual(len(backup_files()), BACKUP_LIMIT)
