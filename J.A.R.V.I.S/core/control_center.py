"""JarvisOS Control Center — ui_theme.json hot-reload (Windows edition)."""
from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

_lock = threading.RLock()
_THEMES = {
    "cyan": {"primary": "#00e5ff", "secondary": "#0a1628", "accent": "#1596ff"},
    "amber": {"primary": "#ffb300", "secondary": "#1a1200", "accent": "#ff8f00"},
    "matrix": {"primary": "#00ff66", "secondary": "#001a0d", "accent": "#00cc55"},
    "crimson": {"primary": "#ff1744", "secondary": "#1a0008", "accent": "#d50000"},
}

def _base() -> Path:
    return Path(__file__).resolve().parent.parent

def _path() -> Path:
    return _base() / "config" / "ui_theme.json"

_DEFAULTS: dict[str, Any] = {
    "theme_id": "cyan",
    "primary": "#00e5ff",
    "secondary": "#0a1628",
    "accent": "#1596ff",
    "opacity": 0.92,
    "font_scale": 1.0,
    "core_style": "pulse",
    "boot_selector_enabled": True,
    "boot_timeout_sec": 10,
    "boot_default": "jarvisos",
    "operation_mode": "offline",
    "fast_path_enabled": True,
    "llm_model": "jarvis-os-coder",
    "llm_temperature": 0.15,
    "llm_num_ctx": 16384,
    "stt_backend": "whisper_local",
    "tts_backend": "piper",
    "data_dir": "J:\\Jarvis_Memory",
    "ollama_models": "J:\\Jarvis_Memory\\Ollama",
}

def load() -> dict[str, Any]:
    with _lock:
        data = dict(_DEFAULTS)
        try:
            raw = json.loads(_path().read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
        except Exception:
            pass
        return data

def save(updates: dict[str, Any] | None = None, **kwargs) -> dict[str, Any]:
    with _lock:
        data = load()
        if updates:
            data.update(updates)
        data.update(kwargs)
        if data.get("theme_id") in _THEMES:
            data.update(_THEMES[data["theme_id"]])
        path = _path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        return data

def apply_theme(theme_id: str) -> dict[str, Any]:
    if theme_id not in _THEMES:
        raise ValueError(f"Tema inválido: {theme_id}")
    return save(theme_id=theme_id)

def set_operation_mode(mode: str) -> dict[str, Any]:
    mode = mode.strip().lower()
    if mode not in ("offline", "online"):
        raise ValueError("offline|online")
    return save(operation_mode=mode)
