"""Piper urgency presets: calm / normal / alert."""
from __future__ import annotations

PRESETS = {
    "calm": {"length_scale": 1.15, "noise_scale": 0.4, "beep": False},
    "normal": {"length_scale": 1.0, "noise_scale": 0.667, "beep": False},
    "alert": {"length_scale": 0.92, "noise_scale": 0.8, "beep": True},
}


def resolve_urgency(level: str | None) -> dict:
    key = (level or "normal").strip().lower()
    return dict(PRESETS.get(key, PRESETS["normal"]))
