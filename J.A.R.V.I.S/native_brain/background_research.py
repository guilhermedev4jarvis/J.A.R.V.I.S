"""Pesquisa web em segundo plano integrada ao pipeline de resposta do J.A.R.V.I.S."""
from __future__ import annotations

import threading
from typing import Callable, Optional

_IN_FLIGHT: set[str] = set()
_LOCK = threading.Lock()


def _deliver_through_jarvis_prompt(topic: str, raw_answer: str) -> None:
    formatted = (
        f"Senhor, concluí a pesquisa em segundo plano sobre {topic}. "
        f"{raw_answer}"
    )

    # Envia para o barramento principal de resposta/chat do J.A.R.V.I.S.
    try:
        from core.event_bus import publish
        publish("jarvis.assistant.reply", {
            "topic": topic,
            "text": formatted,
            "speak": True,
            "source": "background_research",
        })
        publish("ui.chat.message", {
            "role": "assistant",
            "text": formatted,
        })
    except Exception:
        pass

    # Aciona o sintetizador de voz configurado (Piper Neural Local)
    try:
        from core import tts
        speak_fn = getattr(tts, "speak", None) or getattr(tts, "say", None)
        if callable(speak_fn):
            speak_fn(formatted)
    except Exception:
        pass


def search_and_learn_async(
    query: str,
    on_ready: Optional[Callable[[str, str], None]] = None,
) -> bool:
    topic = (query or "").strip()
    if not topic:
        return False
    key = topic.lower()
    with _LOCK:
        if key in _IN_FLIGHT:
            return False
        _IN_FLIGHT.add(key)

    def _worker() -> None:
        try:
            from native_brain.auto_updater import auto_update_topic
            from native_brain.bridge import get_brain

            res = auto_update_topic(topic, run_training=True)
            if res.get("status") == "success":
                brain = get_brain()
                brain.reload()
                answer = brain.generate_response(topic)
                if on_ready is not None:
                    on_ready(topic, answer)
                else:
                    _deliver_through_jarvis_prompt(topic, answer)
        finally:
            with _LOCK:
                _IN_FLIGHT.discard(key)

    t = threading.Thread(target=_worker, name=f"jarvis-bg-{key[:20]}", daemon=True)
    t.start()
    return True
