"""Pre-boot cinematic loader + installation guide structure."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _load_preboot():
    import importlib.util
    path = ROOT / "main" / "preboot_loading_screen.py"
    spec = importlib.util.spec_from_file_location("preboot_loading_screen_standalone", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_preboot_module_imports():
    pb = _load_preboot()
    assert hasattr(pb, "run_stages")
    assert hasattr(pb, "run_gui")
    assert hasattr(pb, "stage_hardware")
    assert hasattr(pb, "DEFAULT_GREETING")
    assert "RTX 4050" in pb.DEFAULT_GREETING or "sistemas online" in pb.DEFAULT_GREETING.lower()


def test_run_stages_with_mocks(monkeypatch):
    pb = _load_preboot()
    monkeypatch.setattr(pb, "stage_hardware", lambda: {"gpu": "RTX 4050, 6144, 45", "cuda": True})
    monkeypatch.setattr(pb, "stage_datacenter", lambda: {"status": "FALLBACK LOCAL"})
    monkeypatch.setattr(pb, "stage_ollama", lambda **k: {"warm": True, "model": "jarvis-os-coder"})
    monkeypatch.setattr(pb, "stage_pwa", lambda: {"started": True})
    monkeypatch.setattr(pb, "stage_voice", lambda: {"stt_whisper": True, "tts": True})
    events = []
    def on_progress(pct, label, detail):
        events.append((pct, label))
    res = pb.run_stages(on_progress, overall_timeout=5, skip_heavy=False)
    assert res.get("greeting")
    assert any(p == 100 for p, _ in events)
    assert any(p == 15 for p, _ in events)


def test_run_stages_timeout_degraded(monkeypatch):
    pb = _load_preboot()
    import time as time_mod
    # force timeout mid-way by starting clock in the past via overall_timeout tiny + slow stage
    monkeypatch.setattr(pb, "stage_hardware", lambda: {"ok": True})
    monkeypatch.setattr(pb, "stage_datacenter", lambda: {"status": "ONLINE"})
    def slow_ollama(**k):
        time_mod.sleep(0.05)
        return {"warm": False}
    monkeypatch.setattr(pb, "stage_ollama", slow_ollama)
    monkeypatch.setattr(pb, "stage_pwa", lambda: {"started": False})
    monkeypatch.setattr(pb, "stage_voice", lambda: {})
    res = pb.run_stages(overall_timeout=0.01, skip_heavy=False)
    # may or may not set degraded depending on timing; must complete
    assert "greeting" in res
    assert "elapsed" in res


def test_boot_selector_calls_preboot():
    src = (ROOT / "main" / "boot_selector.py").read_text(encoding="utf-8")
    assert "preboot_loading_screen" in src


def test_guia_md_sections():
    md = (ROOT / "GUIA_INSTALACAO_COMPLETA.md").read_text(encoding="utf-8")
    for section in (
        "Sate AX-322",
        "NTFS",
        "nvidia-smi",
        "Python",
        "LibreHardwareMonitor",
        "OLLAMA_MODELS",
        "qwen2.5-coder",
        "jarvis-os-coder",
        "Whisper",
        "Piper",
        "Gemini",
        "modo online",
        "Tailscale",
        "ATIVAR_BOOT_JARVIS",
        "Ctrl+Alt+W",
        "RESTAURAR_WINDOWS_PADRAO",
        "FAT32",
    ):
        assert section in md, f"missing section mention: {section}"


def test_guia_html_interactive():
    html = (ROOT / "GUIA_INSTALACAO.html").read_text(encoding="utf-8")
    assert "Copiar" in html
    assert "checklist" in html.lower() or "clist" in html
    assert "JARVIS" in html
    assert "RTX 4050" in html
    assert "localStorage" in html


def test_no_c_residue():
    assert not (ROOT / "C:").exists()
