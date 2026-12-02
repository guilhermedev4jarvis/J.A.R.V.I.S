"""Background episodic facts → native vector memory + sqlite best-effort."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "memory" / "episodic_memory.db"


def index_fact(text: str, *, source: str = "runtime") -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        return {"ok": False}
    out: dict[str, Any] = {"ok": True}
    try:
        from native_brain.bridge import get_brain
        out["native"] = get_brain().memory_add(f"{source}: {text}")
    except Exception as e:
        out["native_error"] = type(e).__name__
    try:
        DB.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(str(DB))
        con.execute(
            "CREATE TABLE IF NOT EXISTS episodes (id INTEGER PRIMARY KEY, ts REAL, source TEXT, text TEXT)"
        )
        con.execute(
            "INSERT INTO episodes(ts, source, text) VALUES (?,?,?)",
            (time.time(), source, text[:2000]),
        )
        con.commit()
        con.close()
        out["db"] = True
    except Exception as e:
        out["db_error"] = type(e).__name__
    return out


def recall(query: str) -> dict[str, Any]:
    try:
        from native_brain.bridge import get_brain
        text, score = get_brain().memory_search(query)
        return {"ok": True, "text": text, "score": score}
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
