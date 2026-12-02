"""Briefing matinal local com clima, lembretes e resumo da sessão anterior."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from core.outcome import done

def _safe_call(fn, *args, **kwargs) -> str:
    try:
        result = fn(*args, **kwargs)
        if isinstance(result, dict):
            return str(result.get("message") or result.get("summary") or result.get("script") or "")[:1200]
        text = str(result or "").strip()
        return text[:1200]
    except Exception:
        return ""

def run(parameters=None, player=None, session_memory=None, **ctx):
    params = parameters or {}
    speak_raw = params.get("speak", False)
    should_speak = speak_raw is True or str(speak_raw).strip().lower() in ("1", "true", "yes", "sim")
    weather_txt = reminders_txt = session_txt = ""
    try:
        from actions.web_media import _radar_climatico_rp_impl as weather
        weather_txt = _safe_call(weather.run, {})
    except Exception:
        pass
    try:
        from actions.productivity import _lembretes_persistentes_impl as reminders
        reminders_txt = _safe_call(reminders.run, {"action": "list"})
    except Exception:
        pass
    try:
        from memory.memory_manager import pop_last_session
        previous = pop_last_session()
        if isinstance(previous, dict):
            session_txt = str(previous.get("summary") or "")[:600]
    except Exception:
        pass

    parts = [f"Bom dia. Hoje é {datetime.now().strftime('%d/%m/%Y')}."]
    if weather_txt:
        parts.append(f"Clima: {weather_txt}")
    if reminders_txt:
        parts.append(f"Lembretes: {reminders_txt}")
    if session_txt:
        parts.append(f"Resumo da última sessão: {session_txt}")
    if len(parts) == 1:
        parts.append("Não encontrei informações adicionais para este briefing.")
    script = " ".join(parts)
    spoken = False
    if should_speak and player is not None:
        try:
            from actions.security._security_vision import speak_short
            speak_short(script, player=player)
            spoken = True
        except Exception:
            spoken = False
    payload: dict[str, Any] = {"script": script, "spoken": spoken,
                               "sources": [name for name, val in (("weather", weather_txt), ("reminders", reminders_txt), ("previous_session", session_txt)) if val]}
    return done("briefing_matinal_contexto", **payload)
