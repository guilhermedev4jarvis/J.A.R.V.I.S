"""Thread-safe bridge: vision/context -> HUD overlays."""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import dataclass, asdict
from typing import Any, Iterator

_overlay_q: queue.Queue = queue.Queue(maxsize=64)
_lock = threading.Lock()


@dataclass
class OverlayHint:
    x: int
    y: int
    w: int
    h: int
    label: str = ""
    ttl_sec: float = 3.0
    kind: str = "reticle"
    created: float = 0.0

    def __post_init__(self) -> None:
        if not self.created:
            self.created = time.time()

    def expired(self) -> bool:
        return (time.time() - self.created) > self.ttl_sec


def push_overlay(x: int, y: int, w: int, h: int, label: str = "", ttl_sec: float = 3.0, kind: str = "reticle") -> None:
    hint = OverlayHint(int(x), int(y), int(w), int(h), label=str(label or ""), ttl_sec=float(ttl_sec), kind=kind)
    try:
        _overlay_q.put_nowait(hint)
    except queue.Full:
        try:
            _overlay_q.get_nowait()
        except queue.Empty:
            pass
        try:
            _overlay_q.put_nowait(hint)
        except queue.Full:
            pass


def drain_overlays(max_items: int = 16) -> list[OverlayHint]:
    out: list[OverlayHint] = []
    for _ in range(max_items):
        try:
            item = _overlay_q.get_nowait()
        except queue.Empty:
            break
        if not item.expired():
            out.append(item)
    return out


def overlay_dicts() -> list[dict[str, Any]]:
    return [asdict(h) for h in drain_overlays()]
