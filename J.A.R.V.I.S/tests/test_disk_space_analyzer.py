"""Disk X-ray analyzer tests — only tmp_path, no real C:\\ writes."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def _tree(tmp: Path):
    (tmp / "big").mkdir()
    (tmp / "big" / "a.bin").write_bytes(b"x" * 2_000_000)
    (tmp / "small").mkdir()
    (tmp / "small" / "b.txt").write_text("hi")
    (tmp / "cache_tmp").mkdir()
    (tmp / "cache_tmp" / "c.tmp").write_bytes(b"y" * 500_000)
    return tmp


def test_analyze_path_ranking(tmp_path):
    root = _tree(tmp_path)
    from actions.system._disk_space_analyzer_impl import analyze_path, _bytes_gb
    data = analyze_path(str(root), max_workers=2, top_dirs=10, top_files=10)
    assert data["root"]
    assert data["top_directories"]
    top = data["top_directories"][0]
    assert top["size_gb"] >= _bytes_gb(2_000_000) - 0.01
    assert any("big" in d["path"] for d in data["top_directories"])
    assert data["elapsed_sec"] >= 0


def test_permission_and_symlink_resilience(tmp_path):
    root = _tree(tmp_path)
    link = tmp_path / "loop"
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
    except OSError:
        pass
    from actions.system._disk_space_analyzer_impl import analyze_path
    data = analyze_path(str(root), max_workers=2)
    assert "top_directories" in data


def test_safe_cleanup_blocks_critical(tmp_path, monkeypatch):
    from actions.system._disk_space_analyzer_impl import safe_clean_temps, _is_critical
    assert _is_critical(str(tmp_path / "Windows" / "System32"))
    assert _is_critical(r"J:\Jarvis_Memory\Ollama")
    # cleaning unknown path not in allowlist errors out
    r = safe_clean_temps([str(tmp_path / "not_allowed")])
    assert r["errors"]


def test_tool_handler_analyze(tmp_path):
    root = _tree(tmp_path)
    from actions.system.disk_space_analyzer import handler
    r = handler(parameters={"action": "analyze", "path": str(root)})
    assert r is not None
    assert "done" in str(r).lower() or "top" in str(r).lower() or "message" in str(r).lower()


def test_cleanup_requires_confirm():
    from actions.system.disk_space_analyzer import handler
    r = handler(parameters={"action": "cleanup"})
    assert "ask" in str(r).lower() or "confirm" in str(r).lower()


def test_validate_datacenter_api():
    from core.paths import validate_datacenter
    v = validate_datacenter()
    assert "warnings" in v and "ok_for_ollama" in v


def test_server_storage_route_present():
    src = (ROOT / "server" / "app.py").read_text(encoding="utf-8")
    assert "/api/storage/analyze" in src
