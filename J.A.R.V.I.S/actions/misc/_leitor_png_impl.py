"""Implementação gerada para leitor_png."""
from __future__ import annotations

from core.outcome import done


def run(parameters=None, **_ctx) -> str:
    params = dict(parameters or {})
    query = str(params.get("query") or params.get("action") or "").strip()
    return done("leitor_png", message="Skill gerada. Implemente a lógica.", query=query)
