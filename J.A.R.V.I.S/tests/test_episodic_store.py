from __future__ import annotations

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from datetime import date


def test_episodic_sqlite_index_and_daily_markdown(tmp_path, monkeypatch):
    from memory import episodic_store as store

    monkeypatch.setattr(store, "_DB", tmp_path / "episodes.db")
    monkeypatch.setattr(store, "_DAILY_DIR", tmp_path / "daily")
    entry = {
        "ts": "2026-11-27T09:30:00", "role": "user",
        "text": "Quero lembrar do projeto JARVIS e do modelo Qwen local.",
        "summary": "Projeto JARVIS com Qwen local", "entities": ["jarvis", "qwen"],
    }
    assert store.append_episode(entry)
    hits = store.search_episodes("projeto Qwen", limit=5)
    assert hits and hits[0]["role"] == "user"
    report = store.compact_day(date(2026, 11, 27))
    assert report["created"] is True
    assert (tmp_path / "daily" / "2026-11-27.md").is_file()
    assert store.stats()["episodes_indexed"] == 1


def test_legacy_jsonl_backfill_is_idempotent(tmp_path, monkeypatch):
    import json
    from memory import episodic_store as store

    monkeypatch.setattr(store, "_DB", tmp_path / "episodes.db")
    legacy = tmp_path / "episodes.jsonl"
    entry = {
        "ts": "2026-11-26T08:10:00", "role": "assistant",
        "text": "Resumo legado do JARVIS e Qwen", "summary": "Memória antiga",
        "entities": ["jarvis", "qwen"],
    }
    legacy.write_text(json.dumps(entry, ensure_ascii=False) + "\n", encoding="utf-8")

    first = store.backfill_jsonl(legacy)
    second = store.backfill_jsonl(legacy)
    assert first == {"read": 1, "inserted": 1}
    assert second == {"read": 1, "inserted": 0}
    assert store.stats()["episodes_indexed"] == 1
