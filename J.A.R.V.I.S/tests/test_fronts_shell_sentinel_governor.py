from __future__ import annotations
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_presence_states():
    from core import presence_sentinel as ps
    assert ps.STATE_PRESENT == "PRESENT"
    assert hasattr(ps, "start_background")
    assert hasattr(ps, "note_face")


def test_resource_governor_unload_payload_shape():
    from core import resource_governor as rg
    assert hasattr(rg, "unload_ollama")
    cfg = (ROOT / "config" / "resource_governor.json")
    assert cfg.is_file()
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert "heavy_processes" in data
    assert data.get("vram_threshold_pct", 0) >= 50


def test_ui_bridge_overlay():
    from ui.bridge import push_overlay, drain_overlays
    push_overlay(10, 10, 100, 40, label="test", ttl_sec=5)
    items = drain_overlays()
    assert items and items[0].label == "test"


def test_screen_context_error_regex():
    from core.screen_context_triggers import _analyze_text
    r = _analyze_text("Traceback (most recent call last):\nError: boom", source="t")
    assert "error_pattern" in r.get("hints", [])


def test_tts_urgency_presets():
    from providers.tts_emotion import resolve_urgency
    assert resolve_urgency("calm")["length_scale"] > 1.0
    assert resolve_urgency("alert")["length_scale"] < 1.0


def test_boot_theme_five_seconds():
    theme = json.loads((ROOT / "config" / "ui_theme.json").read_text(encoding="utf-8"))
    assert int(theme.get("boot_timeout_sec", 0)) == 5


def test_ativar_restaurar_hkcu():
    at = (ROOT / "ATIVAR_BOOT_JARVIS.ps1").read_text(encoding="utf-8", errors="replace")
    re = (ROOT / "RESTAURAR_WINDOWS_PADRAO.ps1").read_text(encoding="utf-8", errors="replace")
    assert "HKCU:" in at and "Winlogon" in at
    assert "explorer.exe" in re
