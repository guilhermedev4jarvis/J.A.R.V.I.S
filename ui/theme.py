"""UI theme, palette, layout constants and pure geometry helpers."""
from __future__ import annotations

import json
import math
import os
import platform
import sys
from pathlib import Path
from typing import Any, Optional

try:
    from PyQt6.QtGui import QColor
except Exception:  # pragma: no cover
    QColor = None  # type: ignore

# Package at <root>/ui/*.py → project root is parents[1]
def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[1]

BASE_DIR = _base_dir()
CONFIG_DIR = BASE_DIR / "config"
API_FILE = CONFIG_DIR / "api_keys.json"

APP_NAME = "J.A.R.V.I.S."
APP_AUTHOR = "Guilherme"
APP_VERSION = "MARK LXI"
APP_PROTOCOL = APP_VERSION.split()[-1]

_DEFAULT_W, _DEFAULT_H = 1100, 720
_MIN_W, _MIN_H = 820, 580
_LEFT_W = 148
_RIGHT_W = 340
_OS = platform.system()

class C:
    BG        = "#000000"
    PANEL     = "#0a0a0a"
    PANEL2    = "#161616"
    BORDER    = "#353535"
    BORDER_B  = "#858585"
    BORDER_A  = "#5b5b5b"
    PRI       = "#ffffff"
    PRI_DIM   = "#b8b8b8"
    PRI_GHO   = "#222222"
    ACC       = "#ececec"
    ACC2      = "#dcdcdc"
    GREEN     = "#f5f5f5"
    GREEN_D   = "#a0a0a0"
    RED       = "#c4c4c4"
    MUTED_C   = "#777777"
    TEXT      = "#f2f2f2"
    TEXT_DIM  = "#888888"
    TEXT_MED  = "#cacaca"
    WHITE     = "#eeeeee"
    DARK      = "#060606"
    BAR_BG    = "#1b1b1b"
    TEXT_GOOD = "#e8e8e8"
    TEXT_INFO = "#a8a8a8"
    TEXT_BAD  = "#696969"


_PALETTE_KEYS = (
    "BG", "PANEL", "PANEL2", "BORDER", "BORDER_B", "BORDER_A",
    "PRI", "PRI_DIM", "PRI_GHO", "ACC", "ACC2", "GREEN", "GREEN_D",
    "RED", "MUTED_C", "TEXT", "TEXT_DIM", "TEXT_MED", "WHITE", "DARK",
    "BAR_BG", "TEXT_GOOD", "TEXT_INFO", "TEXT_BAD",
)
_PALETTE_DEFAULTS: dict[str, str] = {k: getattr(C, k) for k in _PALETTE_KEYS}
DEFAULT_UI_PALETTE: dict[str, str] = dict(_PALETTE_DEFAULTS)
DEFAULT_UI_COLOR = _PALETTE_DEFAULTS["PRI"]


def _valid_hex_color(value: str) -> bool:
    value = str(value or "").strip()
    if len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
        return True
    except ValueError:
        return False


def apply_ui_palette(palette: dict[str, str]) -> bool:
    if not isinstance(palette, dict):
        return False
    updated = {}
    for key in _PALETTE_KEYS:
        value = palette.get(key, getattr(C, key))
        if not _valid_hex_color(value):
            return False
        updated[key] = str(value).strip().lower()
    for key, value in updated.items():
        setattr(C, key, value)
    return True


def apply_ui_accent(accent_hex: str) -> bool:
    if not _valid_hex_color(accent_hex):
        return False
    palette = {key: getattr(C, key) for key in _PALETTE_KEYS}
    palette["PRI"] = accent_hex.strip().lower()
    return apply_ui_palette(palette)


def current_palette() -> dict[str, str]:
    return {key: getattr(C, key) for key in _PALETTE_KEYS}


def qcol(h: str, a: int = 255) -> QColor:
    c = QColor(h); c.setAlpha(a); return c

