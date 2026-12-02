"""Windows JarvisOS edition v2.5 — boot, paths, game mode, telemetry, PWA APIs."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_no_residual_c_drive_folder():
    assert not (ROOT / "C:").exists()
    assert not (ROOT / "C").is_dir() or not any((ROOT / "C").iterdir()) if (ROOT / "C").exists() else True


def test_modelfile_gpu():
    t = (ROOT / "Modelfile").read_text(encoding="utf-8")
    assert "num_gpu" in t and "keep_alive" in t and "qwen2.5-coder:7b" in t


def test_paths_env_only_tmp(monkeypatch, tmp_path):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "JM"))
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    if "core.paths" in sys.modules:
        del sys.modules["core.paths"]
    from core.paths import get_data_dir, ensure_data_layout, ollama_models_dir
    d = get_data_dir()
    assert str(tmp_path) in str(d)
    layout = ensure_data_layout()
    assert "data_dir" in layout
    # must not create project-root C:
    assert not (ROOT / "C:").exists()


def test_paths_no_drive_letter_mkdir_on_linux(monkeypatch):
    monkeypatch.delenv("JARVIS_DATA_DIR", raising=False)
    if "core.paths" in sys.modules:
        del sys.modules["core.paths"]
    from core.paths import get_data_dir, datacenter_available, _writable
    assert datacenter_available() is False or sys.platform.startswith("win")
    assert _writable(Path("C:/JARVIS")) is False or sys.platform.startswith("win")
    d = get_data_dir()
    assert "C:" not in str(d) or sys.platform.startswith("win")


def test_boot_selector_module_imports():
    import importlib.util
    path = ROOT / "main" / "boot_selector.py"
    spec = importlib.util.spec_from_file_location("boot_selector_standalone", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert hasattr(mod, "run_gui")
    src = path.read_text(encoding="utf-8")
    assert "pwa_server" in src or "server" in src


def test_boot_scripts_exist():
    assert (ROOT / "INICIAR_BOOT_SELECTOR.bat").is_file()
    assert (ROOT / "ATIVAR_BOOT_JARVIS.ps1").is_file()
    assert (ROOT / "RESTAURAR_WINDOWS_PADRAO.ps1").is_file()


def test_game_mode_vram_stop(monkeypatch):
    from actions.system import windows_os_shell as w
    monkeypatch.setattr(w, "_ollama_stop_model", lambda: "VRAM liberada")
    monkeypatch.setattr(w, "_start_explorer", lambda: None)
    monkeypatch.setattr(w, "_high_performance", lambda: None)
    monkeypatch.setattr(w, "_launch_fortnite", lambda: "FN ok")
    r = w.handler(parameters={"action": "game_mode", "app": "fortnite"})
    assert "done" in str(r).lower() or "VRAM" in str(r) or "game" in str(r).lower()


def test_fast_path_game_and_mode():
    from core.fast_path import try_fast_path
    assert try_fast_path("ativar modo jogo")["action"] == "windows_os_shell"
    assert try_fast_path("usar gemini")["params"].get("mode") == "online" or try_fast_path("usar gemini")["action"] == "switch_mode"
    assert try_fast_path("modo local")["params"].get("mode") == "offline" or try_fast_path("modo local")["action"] == "switch_mode"


def test_control_center_hot_reload():
    from core.control_center import apply_theme, load, save
    save(boot_timeout_sec=7)
    assert load()["boot_timeout_sec"] == 7
    apply_theme("amber")
    assert load()["theme_id"] == "amber"


def test_switch_online_blocked(monkeypatch):
    from actions.ai_core import switch_operation_mode as m
    monkeypatch.setattr(m, "_has_gemini_key", lambda: False)
    monkeypatch.setattr(m, "_internet_ok", lambda: True)
    r = m.handler(parameters={"action": "online"})
    assert "ask" in str(r).lower() or "chave" in str(r).lower()
    monkeypatch.setattr(m, "_has_gemini_key", lambda: True)
    monkeypatch.setattr(m, "_internet_ok", lambda: False)
    r2 = m.handler(parameters={"action": "online"})
    assert "failed" in str(r2).lower() or "internet" in str(r2).lower() or "offline" in str(r2).lower()


def test_hw_telemetry_thermal_fields():
    from actions.system.hw_telemetry import collect, handler
    data = collect()
    assert "cpu" in data
    assert "thermal_status" in data["cpu"] or "temp_c" in data["cpu"]
    # None temp is valid without LibreHardwareMonitor
    assert data["cpu"].get("temp_c") is None or isinstance(data["cpu"]["temp_c"], (int, float))
    r = handler({})
    assert r is not None


def test_server_routes_present():
    src = (ROOT / "server" / "app.py").read_text(encoding="utf-8")
    assert "/api/telemetry" in src
    assert "/api/control-center" in src
    assert "/api/system/game-mode" in src
    assert "hw_telemetry" in src or "hardware" in src


def test_ui_hud_helpers():
    from ui.jarvisos_hud import current_mode_label, telemetry_snapshot
    lbl, col = current_mode_label()
    assert "OFFLINE" in lbl or "ONLINE" in lbl
    assert col.startswith("#")
    snap = telemetry_snapshot()
    assert isinstance(snap, dict)


def test_setup_usb_powercfg():
    texts = []
    for name in ("INSTALAR_JARVIS_OS.ps1", "INICIAR_OFFLINE.bat"):
        f = ROOT / name
        if f.is_file():
            texts.append(f.read_text(encoding="utf-8", errors="replace").lower())
    blob = "\n".join(texts)
    assert ("powercfg" in blob) or ("ollama" in blob) or ("jarvis_external" in blob)



def test_pwa_static_panel():
    assert (ROOT / "server/static/jarvisos-panel.js").is_file()
    idx = (ROOT / "server/static/index.html").read_text(encoding="utf-8", errors="ignore")
    assert "mode-badge" in idx
