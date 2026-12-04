# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import replace
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from direwolf.updates import (
    RELEASES_URL, AppImage, Settings, UpdateError, file_identity, install_appimage, is_newer,
    load_settings, parse_release, save_settings,
)


HEADER = bytes.fromhex("7f454c4602010100414902000000000003003e00")
OLD = HEADER + b"old version"
NEW = HEADER + b"new version"


def response():
    name = "Flydigi-Linux-0.10.0-x86_64.AppImage"
    return {"tag_name": "v0.10.0", "draft": False, "prerelease": False, "assets": [{
        "name": name, "browser_download_url": f"{RELEASES_URL}/download/v0.10.0/{name}",
        "digest": f"sha256:{sha256(NEW).hexdigest()}", "size": len(NEW),
    }]}


class UpdateTests(TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict("os.environ", XDG_CONFIG_HOME=directory))
        self.path = Path(directory, "Test.AppImage")
        self.path.write_bytes(OLD)
        self.path.chmod(0o755)
        self.target = AppImage(self.path, file_identity(self.path.stat()))
        self.release = parse_release(response())

    def test_uses_stable_versions_and_requires_official_checked_asset(self):
        self.assertTrue(is_newer(self.release, "0.9.9"))
        self.assertFalse(is_newer(self.release, "0.10.0"))
        self.assertFalse(is_newer(self.release, None))
        record = response()
        record["assets"][0]["browser_download_url"] = "https://example.org/update.AppImage"
        self.assertIsNone(parse_release(record).appimage)
        record["prerelease"] = True
        with self.assertRaises(UpdateError):
            parse_release(record)

    def test_verified_update_replaces_the_image_and_cannot_repeat_for_old_launch(self):
        with patch("direwolf.updates.open_github", return_value=BytesIO(NEW)):
            install_appimage(self.target, self.release, "0.9.9")
        self.assertEqual(self.path.read_bytes(), NEW)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o755)
        with self.assertRaisesRegex(UpdateError, "already changed"):
            install_appimage(self.target, self.release, "0.9.9")

    def test_failed_verification_and_cancel_leave_original_image_intact(self):
        with patch("direwolf.updates.open_github", return_value=BytesIO(OLD)):
            with self.assertRaisesRegex(UpdateError, "did not match"):
                install_appimage(self.target, self.release, "0.9.9")
        with patch("direwolf.updates.open_github", return_value=BytesIO(NEW)):
            with self.assertRaisesRegex(UpdateError, "cancelled"):
                install_appimage(self.target, self.release, "0.9.9", lambda: True)
        self.assertEqual(self.path.read_bytes(), OLD)
        self.assertEqual(list(self.path.parent.glob(".flydigi-update-*")), [])

    def test_auto_install_is_opt_in_and_persists(self):
        self.assertEqual(load_settings(), Settings(True, False))
        save_settings(replace(load_settings(), auto_install=True))
        self.assertEqual(load_settings(), Settings(True, True))
