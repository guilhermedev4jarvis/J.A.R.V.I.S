"""Sentinela de presença: OCIOSO / AUSENTE / PRESENTE — orquestra sensores e atuadores."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = ROOT / "config" / "presence_state.json"

STATE_PRESENT = "PRESENT"
STATE_IDLE = "IDLE"
STATE_AWAY = "AWAY"

_lock = threading.Lock()
_state = STATE_PRESENT
_last_face_ts = time.time()
_thread: threading.Thread | None = None
_stop = threading.Event()


def _save(state: str, meta: dict | None = None) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        payload = {"state": state, "ts": time.time(), **(meta or {})}
        STATE_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def get_state() -> str:
    with _lock:
        return _state


def note_face(present: bool) -> None:
    global _last_face_ts, _state
    with _lock:
        if present:
            _last_face_ts = time.time()
            if _state != STATE_PRESENT:
                _state = STATE_PRESENT
                _save(_state, {"event": "face_return"})
                _on_present()


def _on_idle() -> None:
    try:
        # dim brightness best-effort
        from actions.system import computer_settings  # type: ignore
        if hasattr(computer_settings, "set_brightness"):
            computer_settings.set_brightness(20)
    except Exception:
        try:
            import subprocess, sys
            if sys.platform == "win32":
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command",
                     "(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods).WmiSetBrightness(1,20)"],
                    timeout=8, capture_output=True,
                )
        except Exception:
            pass


def _on_away() -> None:
    import subprocess, sys
    try:
        if sys.platform == "win32":
            subprocess.run(["rundll32.exe", "user32.dll,LockWorkStation"], timeout=5, check=False)
    except Exception:
        pass
    for mod_path in (
        "actions.security.sentinel_patrol",
        "actions.security._sentinel_patrol_impl",
        "actions.smarthome.simulador_presenca",
        "actions.system.simulador_presenca",
    ):
        try:
            import importlib
            m = importlib.import_module(mod_path)
            for fn in ("start", "activate", "enable", "run"):
                if hasattr(m, fn):
                    getattr(m, fn)()
                    break
        except Exception:
            continue


def _on_present() -> None:
    for mod_path in (
        "actions.security.sentinel_patrol",
        "actions.security._sentinel_patrol_impl",
    ):
        try:
            import importlib
            m = importlib.import_module(mod_path)
            for fn in ("stop", "deactivate", "disable"):
                if hasattr(m, fn):
                    getattr(m, fn)()
                    break
        except Exception:
            continue


def _probe_face() -> bool | None:
    """Return True/False if face detected, None if sensor unavailable."""
    try:
        from actions.desktop import guardiao_postura
        if hasattr(guardiao_postura, "face_present"):
            return bool(guardiao_postura.face_present())
    except Exception:
        pass
    try:
        from core import boot_biometrics
        if hasattr(boot_biometrics, "quick_face_check"):
            return bool(boot_biometrics.quick_face_check())
    except Exception:
        pass
    return None


def _loop(idle_sec: float = 180.0, away_sec: float = 300.0, period: float = 2.0) -> None:
    global _state, _last_face_ts
    while not _stop.is_set():
        face = _probe_face()
        now = time.time()
        with _lock:
            if face is True:
                _last_face_ts = now
                if _state != STATE_PRESENT:
                    _state = STATE_PRESENT
                    _save(_state)
                    _on_present()
            elif face is False or face is None:
                # if sensor missing, only advance on explicit False; None keeps present
                if face is False:
                    elapsed = now - _last_face_ts
                    if elapsed >= away_sec and _state != STATE_AWAY:
                        _state = STATE_AWAY
                        _save(_state, {"elapsed": elapsed})
                        _on_away()
                    elif elapsed >= idle_sec and _state == STATE_PRESENT:
                        _state = STATE_IDLE
                        _save(_state, {"elapsed": elapsed})
                        _on_idle()
        _stop.wait(period)


def start_background(idle_sec: float = 180.0, away_sec: float = 300.0) -> None:
    global _thread
    if _thread and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(
        target=_loop, kwargs={"idle_sec": idle_sec, "away_sec": away_sec},
        name="presence-sentinel", daemon=True,
    )
    _thread.start()
    _save(STATE_PRESENT, {"event": "started"})


def stop_background() -> None:
    _stop.set()
