"""Validate offline-first defaults, JARVIS_DATA_DIR, and jarvis-coder model wiring."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_paths_data_dir_env(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "data"))
    # re-import clean
    if "core.paths" in sys.modules:
        del sys.modules["core.paths"]
    from core.paths import get_data_dir, memory_dir, ensure_data_layout, knowledge_docs_dir
    assert get_data_dir() == (tmp_path / "data").resolve()
    layout = ensure_data_layout()
    assert "data_dir" in layout
    assert memory_dir().exists()
    assert knowledge_docs_dir().exists()


def test_llm_defaults_jarvis_coder(monkeypatch):
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
    if "core.llm_client" in sys.modules:
        del sys.modules["core.llm_client"]
    from core import llm_client
    # patch config load to empty
    monkeypatch.setattr(llm_client, "_load_config", lambda: {})
    url, model = llm_client.get_llm_settings()
    assert model == "jarvis-coder"
    assert "11434" in url


def test_llm_env_overrides(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "custom-model")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
    if "core.llm_client" in sys.modules:
        del sys.modules["core.llm_client"]
    from core import llm_client
    monkeypatch.setattr(llm_client, "_load_config", lambda: {})
    url, model = llm_client.get_llm_settings()
    assert model == "custom-model"
    assert url.rstrip("/").endswith("11434")
    assert not url.endswith("/v1")


def test_force_local_from_jarvis_offline(monkeypatch):
    monkeypatch.setenv("JARVIS_OFFLINE", "1")
    if "core.network_fallback" in sys.modules:
        del sys.modules["core.network_fallback"]
    from core import network_fallback as nf
    nf.reset_cache()
    assert nf.is_force_local() is True
    use_local, reason = nf.should_use_local()
    assert use_local is True
    assert reason in ("offline_mode", "force_local")


def test_modelfile_exists_and_valid():
    mf = ROOT / "Modelfile"
    assert mf.is_file(), "Modelfile must exist at project root"
    text = mf.read_text(encoding="utf-8")
    assert "FROM qwen2.5-coder:7b" in text
    assert "num_ctx" in text
    assert "16384" in text
    assert "temperature" in text
    assert "J.A.R.V.I.S" in text or "JARVIS" in text


def test_setup_scripts_exist():
    assert (ROOT / "INSTALAR_JARVIS_OS.bat").is_file()
    assert (ROOT / "INSTALAR_JARVIS_OS.ps1").is_file()
    assert (ROOT / "INICIAR_OFFLINE.bat").is_file()
    assert (ROOT / "INICIAR_OFFLINE.sh").is_file()
    bat = (ROOT / "INICIAR_OFFLINE.bat").read_text(encoding="utf-8", errors="ignore")
    assert "JARVIS_OFFLINE" in bat
    assert "jarvis-coder" in bat or "LLM_MODEL" in bat


def test_offline_impl_model_name():
    from actions.ai_core._offline_impl import OLLAMA_MODEL
    assert "jarvis-coder" in OLLAMA_MODEL or "qwen2.5-coder" in OLLAMA_MODEL


def test_skill_router_rank_tools_basic():
    from core.skill_router import rank_tools
    decls = [
        {"name": "open_app", "description": "Abre um aplicativo no desktop", "parameters": {}},
        {"name": "web_search", "description": "Pesquisa na internet", "parameters": {}},
        {"name": "code_studio", "description": "Gera e edita codigo Python", "parameters": {}},
    ]
    ranked = rank_tools("escreva um script python", decls, limit=2)
    assert ranked
    assert ranked[0][0]["name"] == "code_studio"


def test_knowledge_store_uses_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_DATA_DIR", str(tmp_path / "kd"))
    if "core.paths" in sys.modules:
        del sys.modules["core.paths"]
    if "core.knowledge_store" in sys.modules:
        del sys.modules["core.knowledge_store"]
    from core import knowledge_store as ks
    # trigger path resolution
    assert "kd" in str(ks._DOCS) or str(tmp_path) in str(ks._DOCS)
