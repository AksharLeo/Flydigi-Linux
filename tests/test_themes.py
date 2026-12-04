# SPDX-License-Identifier: GPL-3.0-only
import os
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from direwolf.themes import THEMES, available_themes, load_theme, save_custom_theme, save_theme, theme_path


class ThemeTests(TestCase):
    def setUp(self):
        config = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=config))

    def test_default_is_neutral_and_slate_preserves_the_previous_colors(self):
        self.assertEqual(load_theme(), "dark")
        self.assertEqual(THEMES["dark"].base, "#1e1e1e")
        self.assertEqual(THEMES["slate"].base, "#10151f")
        save_theme("slate")
        self.assertEqual(load_theme(), "slate")

    def test_create_and_edit_custom_theme_preserves_selection(self):
        palette = THEMES["mocha"]._replace(name="My purple theme", accent="#a348bf")
        key = save_custom_theme(palette)
        save_theme(key)
        self.assertEqual(load_theme(), key)
        self.assertEqual(available_themes()[key], palette)
        edited = palette._replace(name="My night theme")
        self.assertEqual(save_custom_theme(edited, key), key)
        self.assertEqual(available_themes()[key], edited)
        self.assertEqual(load_theme(), key)

    def test_invalid_custom_color_is_rejected_even_if_file_was_edited_directly(self):
        palette = THEMES["dark"]._replace(name="Custom")
        with self.assertRaisesRegex(ValueError, "hex color"):
            save_custom_theme(palette._replace(accent="red; }"))
        key = save_custom_theme(palette)
        save_theme(key)
        (theme_path().parent / "themes" / f"{key}.json").write_text("[]")
        self.assertNotIn(key, available_themes())
        self.assertEqual(load_theme(), "dark")
