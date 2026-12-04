# SPDX-License-Identifier: GPL-3.0-only

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from direwolf.library import (
    BACKUP_LIMIT, backup_directory, backup_files, backup_is_pinned, backup_label, delete_backup,
    rename_backup, save_backup, set_backup_pinned,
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

    def test_switch_backups_do_not_prune_matching_pc_slot(self):
        pc = save_backup(0, b"PC")
        switch = [save_backup(0, b"Switch", switch=True) for _ in range(BACKUP_LIMIT + 1)]
        self.assertEqual(set(backup_files()), {pc, *switch[1:]})

    def test_manual_delete_removes_the_pin(self):
        pinned = save_backup(0, b"pinned")
        set_backup_pinned(pinned, True)
        delete_backup(pinned)

        self.assertEqual(backup_files(), [])
        self.assertFalse(backup_is_pinned(pinned))

    def test_renaming_preserves_profile_data_pin_and_slot_retention(self):
        original = save_backup(0, b"my profile", switch=True)
        set_backup_pinned(original, True)
        renamed = rename_backup(original, "Practice — gyro")
        self.assertEqual(backup_label(renamed), "Practice — gyro")
        self.assertEqual(renamed.read_bytes(), b"my profile")
        self.assertTrue(backup_is_pinned(renamed))
        self.assertEqual(backup_files(), [renamed])
        for _ in range(BACKUP_LIMIT + 1):
            save_backup(0, b"new profile", switch=True)
        self.assertTrue(renamed.exists())
        self.assertEqual(rename_backup(renamed, ""), original)
        self.assertTrue(backup_is_pinned(original))

    def test_backup_names_cannot_move_the_file_out_of_the_backup_directory(self):
        original = save_backup(0, b"my profile")
        with self.assertRaisesRegex(ValueError, "no slashes"):
            rename_backup(original, "../../different folder")
        self.assertEqual(backup_files(), [original])

    def test_concurrent_saves_keep_the_limit(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda index: save_backup(0, bytes([index])), range(15)))

        self.assertEqual(len(backup_files()), BACKUP_LIMIT)
