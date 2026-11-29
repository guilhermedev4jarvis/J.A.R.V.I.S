"""Captura visual sob demanda para o desktop e a PWA remota.

Os snapshots são pontuais (não há gravação nem transmissão contínua por padrão).
Cada captura publica um evento leve no EventBus para que as rotinas de segurança
já existentes possam observar a atividade sem receber a imagem bruta.
"""
from __future__ import annotations

import asyncio
import base64
import time
from typing import Any

from core.outcome import done, failed


def capture_snapshot(source: str = "screen") -> tuple[bytes, str]:
    source = str(source or "screen").strip().lower()
    if source not in {"screen", "webcam"}:
        raise ValueError("source deve ser 'screen' ou 'webcam'")
    from .screen_processor import _capture_camera, _capture_screen
    image, mime = _capture_camera() if source == "webcam" else _capture_screen()
    if not image or len(image) > 12 * 1024 * 1024:
        raise RuntimeError("captura vazia ou acima do limite permitido")
    try:
        from core.event_bus import publish
        publish("vision.remote_snapshot", source=source, mime_type=mime,
                size_bytes=len(image), origin="jarvis")
    except Exception:
        pass
    return image, mime


def live_vision(parameters: dict | None = None, player: Any = None,
                session_memory: Any = None, **ctx: Any) -> str:
    params = dict(parameters or {})
    source = str(params.get("source") or "screen").lower()
    analyze = bool(params.get("analyze", False))
    question = str(params.get("question") or "Descreva o que aparece nesta imagem.")[:1000]
    try:
        image, mime = capture_snapshot(source)
        runtime = getattr(player, "_jarvis_live", None) if player is not None else None
        if analyze:
            if runtime is None or not getattr(runtime, "_loop", None):
                return failed("live_vision", "Runtime principal não está conectado; captura não foi enviada ao LLM.")
            future = asyncio.run_coroutine_threadsafe(
                runtime.remote_send_image(image, mime, question), runtime._loop
            )
            future.result(timeout=12)
        return done(
            "live_vision",
            f"Captura de {source} concluída ({len(image)} bytes, {mime}).",
            {"source": source, "mime_type": mime, "size_bytes": len(image),
             "analysis_sent": analyze,
             "preview_base64": base64.b64encode(image).decode("ascii") if params.get("include_base64") else None},
        )
    except Exception as exc:
        return failed("live_vision", f"{type(exc).__name__}: {str(exc)[:180]}")


TOOL = {
    "name": "live_vision",
    "description": (
        "Captura sob demanda a tela principal ou webcam deste computador. "
        "Use para solicitar uma imagem visual atual. Com analyze=true, envia a imagem "
        "à sessão multimodal principal para análise; não grava nem transmite continuamente."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "source": {"type": "STRING", "enum": ["screen", "webcam"]},
            "analyze": {"type": "BOOLEAN"},
            "question": {"type": "STRING"},
            "include_base64": {"type": "BOOLEAN"},
        },
        "required": ["source"],
    },
    "handler": live_vision,
    "tier": "core",
    "risk": "review",
}
