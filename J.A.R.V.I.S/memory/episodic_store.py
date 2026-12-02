"""SQLite-backed episodic memory and deterministic daily Markdown compaction.

The legacy ``episodes.jsonl`` remains the compatibility/export source. This
module adds a searchable local SQLite index and dated Markdown digests without
requiring an embedding service or a cloud account.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import threading
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

try:
    from core.paths import get_data_dir
    _BASE = get_data_dir()
except Exception:
    _BASE = Path(__file__).resolve().parents[1]
_DB = _BASE / "memory" / "episodic_memory.db"
_DAILY_DIR = _BASE / "memory" / "daily"
_LOCK = threading.RLock()
_STOP = {"para", "com", "uma", "que", "the", "and", "from", "this", "that", "uma", "dos", "das"}


def _connect() -> sqlite3.Connection:
    _DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(_DB), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.execute("""CREATE TABLE IF NOT EXISTS episodes (
        id TEXT PRIMARY KEY, ts TEXT NOT NULL, day TEXT NOT NULL,
        role TEXT NOT NULL, text TEXT NOT NULL, summary TEXT NOT NULL,
        entities TEXT NOT NULL DEFAULT '[]')""")
    conn.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS episodes_fts
        USING fts5(text, summary, entities, content='episodes', content_rowid='rowid')""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS episodes_ai AFTER INSERT ON episodes BEGIN
        INSERT INTO episodes_fts(rowid,text,summary,entities)
        VALUES(new.rowid,new.text,new.summary,new.entities); END""")
    conn.execute("""CREATE TRIGGER IF NOT EXISTS episodes_ad AFTER DELETE ON episodes BEGIN
        INSERT INTO episodes_fts(episodes_fts,rowid,text,summary,entities)
        VALUES('delete',old.rowid,old.text,old.summary,old.entities); END""")
    conn.execute("""CREATE TABLE IF NOT EXISTS daily_summaries (
        day TEXT PRIMARY KEY, path TEXT NOT NULL, summary TEXT NOT NULL,
        episode_count INTEGER NOT NULL, updated_at TEXT NOT NULL)""")
    conn.commit()
    return conn


def append_episode(entry: dict[str, Any]) -> str:
    text = str(entry.get("text") or "").strip()
    if not text:
        return ""
    ts = str(entry.get("ts") or datetime.now().isoformat(timespec="seconds"))
    try:
        day = datetime.fromisoformat(ts.replace("Z", "+00:00")).date().isoformat()
    except Exception:
        day = date.today().isoformat()
    role = str(entry.get("role") or "user")[:24]
    summary = str(entry.get("summary") or "")[:400]
    entities = [str(v)[:80] for v in (entry.get("entities") or [])[:20]]
    digest = hashlib.sha256(f"{ts}|{role}|{text}".encode("utf-8")).hexdigest()
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("INSERT OR IGNORE INTO episodes(id,ts,day,role,text,summary,entities) VALUES(?,?,?,?,?,?,?)",
                         (digest, ts, day, role, text[:12000], summary,
                          json.dumps(entities, ensure_ascii=False)))
            conn.commit()
        finally:
            conn.close()
    return digest


def backfill_jsonl(source: Path | str, max_lines: int = 50000) -> dict[str, int]:
    """Import legacy JSONL entries into SQLite idempotently."""
    path = Path(source)
    if not path.is_file():
        return {"read": 0, "inserted": 0}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()[-max(1, int(max_lines)): ]
    except Exception as exc:
        raise RuntimeError(f"cannot read legacy episodes: {exc}") from exc
    prepared = []
    for line in lines:
        try:
            entry = json.loads(line)
            if not isinstance(entry, dict) or not str(entry.get("text") or "").strip():
                continue
            text = str(entry.get("text") or "").strip()[:12000]
            ts = str(entry.get("ts") or datetime.now().isoformat(timespec="seconds"))
            try:
                day = datetime.fromisoformat(ts.replace("Z", "+00:00")).date().isoformat()
            except Exception:
                day = date.today().isoformat()
            role = str(entry.get("role") or "user")[:24]
            summary = str(entry.get("summary") or "")[:400]
            entities = [str(v)[:80] for v in (entry.get("entities") or [])[:20]]
            digest = hashlib.sha256(f"{ts}|{role}|{text}".encode("utf-8")).hexdigest()
            prepared.append((digest, ts, day, role, text, summary, json.dumps(entities, ensure_ascii=False)))
        except Exception:
            continue
    with _LOCK:
        conn = _connect()
        try:
            # cursor.rowcount counts rows inserted into the base table. The
            # connection's total_changes also includes the FTS5 trigger writes.
            cursor = conn.executemany(
                "INSERT OR IGNORE INTO episodes(id,ts,day,role,text,summary,entities) VALUES(?,?,?,?,?,?,?)",
                prepared,
            )
            inserted = max(0, int(cursor.rowcount))
            conn.commit()
        finally:
            conn.close()
    return {"read": len(prepared), "inserted": int(inserted)}


def search_episodes(query: str, limit: int = 8) -> list[dict[str, Any]]:
    q = str(query or "").strip()
    limit = max(1, min(int(limit or 8), 20))
    if not q:
        return []
    tokens = [t for t in re.findall(r"[\wÀ-ÿ]{2,}", q.lower()) if t not in _STOP]
    if not tokens:
        return []
    with _LOCK:
        conn = _connect()
        try:
            # FTS query terms are quoted individually: user punctuation and
            # operators cannot accidentally become an FTS expression.
            fts_query = " OR ".join('"' + t.replace('"', '""') + '"' for t in tokens)
            try:
                rows = conn.execute("""SELECT e.ts,e.role,e.text,e.summary,e.entities,
                    bm25(episodes_fts) AS rank FROM episodes_fts
                    JOIN episodes e ON e.rowid=episodes_fts.rowid
                    WHERE episodes_fts MATCH ? ORDER BY rank LIMIT ?""",
                    (fts_query, limit)).fetchall()
            except sqlite3.OperationalError:
                rows = []
            return [{"ts": r["ts"], "role": r["role"], "text": r["text"],
                     "summary": r["summary"], "entities": json.loads(r["entities"] or "[]"),
                     "score": float(-(r["rank"] or 0.0)), "method": "sqlite_fts5"}
                    for r in rows]
        finally:
            conn.close()


def compact_day(day: date | str | None = None) -> dict[str, Any]:
    """Create/update a daily Markdown digest and SQLite summary row."""
    if day is None:
        target_day = date.today() - timedelta(days=1)
    elif isinstance(day, date):
        target_day = day
    else:
        target_day = date.fromisoformat(str(day))
    day_key = target_day.isoformat()
    with _LOCK:
        conn = _connect()
        try:
            rows = conn.execute("SELECT ts,role,text,summary,entities FROM episodes WHERE day=? ORDER BY ts",
                                (day_key,)).fetchall()
            if not rows:
                return {"day": day_key, "episodes": 0, "created": False}
            sections: dict[str, list[str]] = {}
            for row in rows:
                role = str(row["role"] or "user").lower()
                label = "Usuário" if role == "user" else "J.A.R.V.I.S." if role in ("assistant", "jarvis") else role.title()
                content = str(row["summary"] or row["text"]).strip().replace("\n", " ")
                if content:
                    sections.setdefault(label, []).append(content[:600])
            lines = [f"# Memória episódica — {day_key}", "",
                     f"Registros consolidados: {len(rows)}", ""]
            for label, entries in sections.items():
                lines.extend([f"## {label}", ""])
                for entry in entries:
                    lines.append(f"- {entry}")
                lines.append("")
            markdown = "\n".join(lines).rstrip() + "\n"
            _DAILY_DIR.mkdir(parents=True, exist_ok=True)
            target = _DAILY_DIR / f"{day_key}.md"
            tmp = target.with_suffix(".md.tmp")
            tmp.write_text(markdown, encoding="utf-8")
            tmp.replace(target)
            summary = " ".join(v for values in sections.values() for v in values[:3])[:2000]
            conn.execute("INSERT INTO daily_summaries(day,path,summary,episode_count,updated_at) "
                         "VALUES(?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET path=excluded.path, "
                         "summary=excluded.summary, episode_count=excluded.episode_count, "
                         "updated_at=excluded.updated_at",
                         (day_key, str(target), summary, len(rows), datetime.now().isoformat(timespec="seconds")))
            conn.commit()
            return {"day": day_key, "episodes": len(rows), "path": str(target), "created": True}
        finally:
            conn.close()


def stats() -> dict[str, Any]:
    with _LOCK:
        conn = _connect()
        try:
            episodes = conn.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
            days = conn.execute("SELECT COUNT(*) FROM daily_summaries").fetchone()[0]
            return {"episodes_indexed": int(episodes), "days_compacted": int(days),
                    "database": str(_DB), "daily_directory": str(_DAILY_DIR)}
        finally:
            conn.close()


class DailyCompactor:
    """Idempotent daemon that compacts the previous day at a local HH:MM."""
    def __init__(self, run_at: str = "02:30") -> None:
        hour, minute = (int(p) for p in run_at.split(":", 1))
        if not 0 <= hour <= 23 or not 0 <= minute <= 59:
            raise ValueError("run_at must be HH:MM")
        self.run_at = time(hour, minute)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self._thread and self._thread.is_alive():
            return True
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="jarvis-memory-daily", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _loop(self) -> None:
        last_day = None
        try:
            from memory.memory_manager import EPISODES_PATH
            migrated = backfill_jsonl(EPISODES_PATH)
            if migrated.get("inserted"):
                print(f"[Memory] legacy episodes indexed: {migrated['inserted']}")
        except Exception as exc:
            print(f"[Memory] legacy index migration skipped: {type(exc).__name__}: {exc}")
        while not self._stop.is_set():
            now = datetime.now()
            if now.time() >= self.run_at and last_day != now.date():
                try:
                    compact_day(now.date() - timedelta(days=1))
                except Exception as exc:
                    print(f"[Memory] daily compaction failed: {type(exc).__name__}: {exc}")
                last_day = now.date()
            next_run = datetime.combine(now.date(), self.run_at)
            if next_run <= now:
                next_run += timedelta(days=1)
            wait_s = max(5.0, min(300.0, (next_run - now).total_seconds()))
            self._stop.wait(wait_s)


__all__ = ["append_episode", "backfill_jsonl", "search_episodes", "compact_day", "stats", "DailyCompactor"]
