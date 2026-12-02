"""Audio ducking via pycaw — lower other apps while Jarvis listens/speaks."""
from __future__ import annotations

import threading
import time
from typing import Any

_saved: dict[int, float] = {}
_lock = threading.Lock()


def _sessions():
    from pycaw.pycaw import AudioUtilities  # type: ignore
    return AudioUtilities.GetAllSessions()


def duck(target_ratio: float = 0.15) -> dict[str, Any]:
    """Reduce all non-python session volumes to target_ratio of current."""
    try:
        sessions = _sessions()
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
    touched = 0
    with _lock:
        _saved.clear()
        for s in sessions:
            try:
                if s.Process and s.Process.name() and "python" in s.Process.name().lower():
                    continue
                vol = s.SimpleAudioVolume
                if vol is None:
                    continue
                cur = float(vol.GetMasterVolume())
                pid = int(s.Process.pid) if s.Process else id(s)
                _saved[pid] = cur
                vol.SetMasterVolume(max(0.0, min(1.0, cur * float(target_ratio))), None)
                touched += 1
            except Exception:
                continue
    return {"ok": True, "sessions": touched}


def restore(fade_ms: int = 500) -> dict[str, Any]:
    try:
        sessions = _sessions()
    except Exception as e:
        return {"ok": False, "error": type(e).__name__}
    steps = max(1, int(fade_ms / 50))
    with _lock:
        targets = dict(_saved)
    if not targets:
        return {"ok": True, "sessions": 0}
    for i in range(1, steps + 1):
        frac = i / steps
        for s in sessions:
            try:
                pid = int(s.Process.pid) if s.Process else id(s)
                if pid not in targets:
                    continue
                vol = s.SimpleAudioVolume
                if vol is None:
                    continue
                cur = float(vol.GetMasterVolume())
                goal = targets[pid]
                vol.SetMasterVolume(cur + (goal - cur) * frac, None)
            except Exception:
                continue
        time.sleep(fade_ms / steps / 1000.0)
    with _lock:
        _saved.clear()
    return {"ok": True, "sessions": len(targets)}
