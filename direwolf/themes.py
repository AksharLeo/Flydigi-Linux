# SPDX-License-Identifier: GPL-3.0-only
"""Station palettes and the desktop theme preference."""

import json
import os
import re
from pathlib import Path
from typing import NamedTuple
from uuid import uuid4

from .library import write_profile


class Theme(NamedTuple):
    name: str
    dark: bool
    base: str
    chrome: str
    surface: str
    overlay: str
    border: str
    text: str
    muted: str
    accent: str
    on_accent: str
    success: str
    warning: str
    error: str

    def css(self):
        return "".join(f"@define-color station_{key} {value};\n"
                       for key, value in zip(self._fields[2:], self[2:]))


THEMES = {
    "dark": Theme("Dark", True, "#1e1e1e", "#252525", "#2b2b2b", "#383838", "#505050",
                  "#f0f0f0", "#bdbdbd", "#86b7ff", "#14233a", "#91d5a6", "#f4c57b", "#ff9fa8"),
    "slate": Theme("Slate", True, "#10151f", "#171e2b", "#1d2839", "#2b3c56", "#374961",
                   "#eef3ff", "#b3c2d9", "#9fc3fa", "#11243d", "#96dab2", "#ffd19d", "#ffb6bf"),
    "mocha": Theme("Catppuccin Mocha", True, "#1e1e2e", "#181825", "#313244", "#45475a", "#585b70",
                   "#cdd6f4", "#bac2de", "#cba6f7", "#1e1e2e", "#a6e3a1", "#f9e2af", "#f38ba8"),
    "amoled": Theme("AMOLED", True, "#000000", "#0a0b0d", "#121518", "#22272c", "#393f45",
                     "#f6f8fb", "#b9c4cc", "#92e0d0", "#092620", "#9ce6b5", "#ffd3a4", "#ffafb7"),
    "light": Theme("Light", False, "#f2f5fa", "#e5ebf4", "#ffffff", "#dbe6f5", "#a8bbd2",
                   "#16273d", "#435a75", "#245eab", "#ffffff", "#176742", "#7b470b", "#a12640"),
}
DEFAULT_THEME = "dark"
CUSTOM_KEY = re.compile(r"custom-[0-9a-f]{32}")
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


def theme_path():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return config / "flydigi-linux" / "theme"


def validate_theme(theme):
    if not isinstance(theme.name, str) or not theme.name.strip() or len(theme.name) > 48 or not theme.name.isprintable():
        raise ValueError("Enter a theme name of 1 to 48 printable characters.")
    if type(theme.dark) is not bool:
        raise ValueError("Choose a light or dark appearance for GTK controls.")
    for key, value in zip(Theme._fields[2:], theme[2:]):
        if not isinstance(value, str) or not HEX_COLOR.fullmatch(value):
            raise ValueError(f"Use a six-digit hex color for {key.replace('_', ' ')}.")
    return theme._replace(name=theme.name.strip())


def available_themes():
    themes = THEMES.copy()
    directory = theme_path().parent / "themes"
    for path in sorted(directory.glob("custom-*.json")):
        if not CUSTOM_KEY.fullmatch(path.stem):
            continue
        try:
            theme = validate_theme(Theme(**json.loads(path.read_text())))
        except (OSError, TypeError, ValueError):
            continue
        themes[path.stem] = theme
    return themes


def load_theme():
    try:
        saved = theme_path().read_text().strip()
    except (OSError, UnicodeError):
        return DEFAULT_THEME
    return saved if saved in available_themes() else DEFAULT_THEME


def save_theme(key):
    if key not in available_themes():
        raise ValueError("Choose a supported theme.")
    path = theme_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_profile(path, f"{key}\n".encode())


def save_custom_theme(theme, key=None):
    theme = validate_theme(theme)
    if key is None:
        key = f"custom-{uuid4().hex}"
    if not CUSTOM_KEY.fullmatch(key):
        raise ValueError("Choose a custom theme to edit.")
    directory = theme_path().parent / "themes"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_profile(directory / f"{key}.json", (json.dumps(theme._asdict(), indent=2) + "\n").encode())
    return key
