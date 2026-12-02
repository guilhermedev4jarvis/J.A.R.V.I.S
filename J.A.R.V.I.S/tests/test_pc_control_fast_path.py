"""PC control routing — must match and dispatch without LLM."""
from __future__ import annotations
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.fast_path import try_fast_path, dispatch_fast_path, handle_utterance


def test_open_settings_variants():
    for phrase in (
        "abrir configurações",
        "abrir configuracoes",
        "open settings",
        "Abrir Configurações",
        "mostra as configuracoes do windows",
    ):
        m = try_fast_path(phrase)
        assert m is not None, phrase
        assert m["action"] == "computer_settings"
        assert m["params"]["action"] == "open_settings"


def test_explorer_browser_notepad():
    assert try_fast_path("abrir explorador de arquivos")["params"]["action"] == "file_explorer"
    assert try_fast_path("abrir o chrome")["action"] == "pc_control"
    assert try_fast_path("bloco de notas")["params"]["app"] == "notepad"
    assert try_fast_path("calculadora")["params"]["app"] == "calc"


def test_volume_brightness():
    assert try_fast_path("aumentar volume")["params"]["action"] == "volume_up"
    assert try_fast_path("diminuir brilho")["params"]["action"] == "brightness_down"
    assert try_fast_path("mutar")["params"]["action"] == "mute"


def test_dispatch_settings_fallback(monkeypatch):
    calls = []
    def fake_start(target, *args):
        calls.append((target,) + args)
        return True
    monkeypatch.setattr("core.fast_path._win_start", fake_start)
    # force computer_settings import failure path by making _run raise
    with mock.patch("core.fast_path._run_computer_settings", side_effect=RuntimeError("x")):
        r = dispatch_fast_path({"action": "computer_settings", "params": {"action": "open_settings"}})
    assert r.get("ok") is True
    assert any("ms-settings" in str(c) for c in calls)


def test_handle_utterance_executes(monkeypatch):
    monkeypatch.setattr("core.fast_path._run_computer_settings", lambda *a, **k: {"ok": True, "mocked": True})
    r = handle_utterance("abrir configuracoes", execute=True)
    assert r and r.get("fast_path")


def test_game_mode_still_works():
    m = try_fast_path("ativar modo jogo")
    assert m and m["action"] == "windows_os_shell"
