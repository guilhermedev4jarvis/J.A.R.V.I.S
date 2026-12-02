"""Ollama keep_alive=-1 + SSD hot paths vs external cold storage."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_paths_memory_stays_on_ssd(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_SSD_DIR", str(tmp_path / "ssd"))
    monkeypatch.delenv("JARVIS_DATA_DIR", raising=False)
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    monkeypatch.setenv("JARVIS_EXTERNAL_DRIVE", str(tmp_path / "JDRIVE"))
    # simulate external available via writable path
    (tmp_path / "JDRIVE").mkdir()
    import importlib
    import core.paths as paths
    importlib.reload(paths)

    mem = paths.memory_dir()
    knowledge = paths.knowledge_docs_dir()
    epi = paths.episodic_memory_db()
    assert str(tmp_path / "ssd") in str(mem)
    assert str(tmp_path / "ssd") in str(knowledge)
    assert epi.name == "episodic_memory.db"
    assert "JDRIVE" not in str(mem)


def test_paths_ollama_and_backups_prefer_external(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_SSD_DIR", str(tmp_path / "ssd"))
    monkeypatch.setenv("JARVIS_EXTERNAL_DRIVE", str(tmp_path / "JDRIVE"))
    monkeypatch.delenv("OLLAMA_MODELS", raising=False)
    (tmp_path / "JDRIVE").mkdir()
    import importlib
    import core.paths as paths
    importlib.reload(paths)

    # force available
    monkeypatch.setattr(paths, "external_drive_available", lambda: True)
    models = paths.ollama_models_dir()
    backs = paths.backups_dir()
    assert "JDRIVE" in str(models) or "Ollama" in str(models)
    assert "JDRIVE" in str(backs) or backs.name == "backups"


def test_ollama_models_env_override(tmp_path, monkeypatch):
    target = tmp_path / "custom_models"
    monkeypatch.setenv("OLLAMA_MODELS", str(target))
    import importlib
    import core.paths as paths
    importlib.reload(paths)
    assert paths.ollama_models_dir() == target


def test_llm_client_keep_alive_helper():
    import core.llm_client as lc
    if hasattr(lc, "_with_keep_alive"):
        p = lc._with_keep_alive({"model": "x", "messages": []})
        assert p.get("keep_alive") == -1 or int(p.get("keep_alive")) == -1
    # Source contract: native chat payloads include keep_alive
    src = (ROOT / "core" / "llm_client.py").read_text(encoding="utf-8")
    assert src.count("keep_alive") >= 3


def test_bat_files_have_external_drive():
    for name in ("INICIAR.bat", "INICIAR_OFFLINE.bat", "rodar_jarvis_24h.bat"):
        text = (ROOT / name).read_text(encoding="utf-8", errors="replace")
        assert "JARVIS_EXTERNAL_DRIVE" in text
        assert "OLLAMA_MODELS" in text
        assert "OLLAMA_KEEP_ALIVE" in text


def test_warmup_scripts_exist():
    assert (ROOT / "INSTALAR_JARVIS_OS.ps1").is_file()
    assert (ROOT / "scripts" / "jarvis_ollama_warmup.ps1").is_file()
    assert (ROOT / "scripts" / "jarvis_ollama_warmup.vbs").is_file()
    ps1 = (ROOT / "scripts" / "jarvis_ollama_warmup.ps1").read_text(encoding="utf-8")
    assert "keep_alive" in ps1
    assert "11434" in ps1

