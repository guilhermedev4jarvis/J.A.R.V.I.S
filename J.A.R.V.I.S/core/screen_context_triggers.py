"""Smart triggers for screen OCR / RAG — avoid per-second screenshots."""
from __future__ import annotations

import re
import threading
import time
from typing import Any

_last_window = ""
_last_clip_hash = ""
_lock = threading.Lock()

ERROR_RE = re.compile(
    r"(Traceback \(most recent call last\)|Error:|Exception:|HTTP\s*[45]\d{2}|FAILED|FATAL)",
    re.I,
)


def on_active_window_change(title: str) -> dict[str, Any] | None:
    global _last_window
    title = (title or "").strip()
    with _lock:
        if not title or title == _last_window:
            return None
        _last_window = title
    return _analyze_text(title, source="window")


def on_clipboard(text: str) -> dict[str, Any] | None:
    global _last_clip_hash
    text = (text or "").strip()
    if len(text) < 40:
        return None
    h = str(hash(text[:500]))
    with _lock:
        if h == _last_clip_hash:
            return None
        _last_clip_hash = h
    return _analyze_text(text, source="clipboard")


def on_help_hotkey() -> dict[str, Any] | None:
    try:
        from actions.desktop import screenshot_ocr  # type: ignore
        if hasattr(screenshot_ocr, "capture_text"):
            text = screenshot_ocr.capture_text()
            return _analyze_text(str(text or ""), source="hotkey")
    except Exception:
        pass
    return None


def _analyze_text(text: str, source: str) -> dict[str, Any]:
    out: dict[str, Any] = {"source": source, "ts": time.time(), "hints": []}
    if ERROR_RE.search(text or ""):
        out["hints"].append("error_pattern")
        # RAG / episodic best-effort
        try:
            from core import knowledge_store
            if hasattr(knowledge_store, "answer_with_citations"):
                out["rag"] = knowledge_store.answer_with_citations(text[:800])
        except Exception:
            pass
        try:
            from memory import episodic_store  # type: ignore
            if hasattr(episodic_store, "search"):
                out["episodic"] = episodic_store.search(text[:200], limit=3)
        except Exception:
            pass
        try:
            from ui.bridge import push_overlay
            push_overlay(40, 40, 320, 48, label="Sugestão disponível (erro detectado)", ttl_sec=5)
        except Exception:
            pass
    return out
