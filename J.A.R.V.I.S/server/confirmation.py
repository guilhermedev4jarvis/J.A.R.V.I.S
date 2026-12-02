"""Utilitários para ações remotas que precisam de aprovação humana explícita."""
from __future__ import annotations

import asyncio
import concurrent.futures
import json
import uuid
from typing import Any

from . import bridge


async def run_action_with_approval(runtime: Any, action_name: str, args: dict,
                                   invoke, *, timeout: float = 90.0) -> str:
    """Use core.confirm so desktop and PWA approve the same pending operation."""
    try:
        from core import confirm
    except Exception:
        return "Ação cancelada: camada de confirmação humana indisponível."
    if confirm.pending_title():
        return "Ação não executada: já existe uma confirmação pendente."

    waiter = bridge.arm_action_waiter(action_name)
    public = {k: v for k, v in (args or {}).items()
              if k.lower() not in {"password", "senha", "token", "api_key", "owner_voice_path"}}
    try:
        detail = json.dumps(public, ensure_ascii=False, default=str)[:500]
    except Exception:
        detail = action_name

    def execute() -> str:
        try:
            value = invoke()
            result = str(value or "Concluído.")
            if not waiter.result.done():
                waiter.result.set_result(result)
            return result
        except Exception as exc:
            if not waiter.result.done():
                waiter.result.set_exception(exc)
            raise

    pending_text = confirm.request(
        key=f"remote-{uuid.uuid4().hex[:8]}",
        title=f"Aprovar ação: {action_name}",
        detail=f"Ação: {action_name}\nParâmetros: {detail}\nOrigem: J.A.R.V.I.S. remoto/assistente",
        run=execute,
    )
    if "[CONFIRMATION_PENDING]" not in str(pending_text):
        bridge.finish_action_waiter(waiter)
        return str(pending_text)

    confirmation = bridge.current_confirmation()
    if confirmation:
        waiter.confirmation_id = confirmation.get("id", "")

    try:
        approved = await asyncio.wait_for(asyncio.wrap_future(waiter.decision), timeout=timeout)
        if not approved:
            return "Ação cancelada pelo usuário. Nenhuma alteração foi feita."
        result = await asyncio.wait_for(asyncio.wrap_future(waiter.result), timeout=timeout)
        return result
    except asyncio.TimeoutError:
        if waiter.confirmation_id:
            bridge.resolve_remote_confirmation(waiter.confirmation_id, False)
        return "Ação cancelada: a aprovação humana expirou."
    finally:
        bridge.finish_action_waiter(waiter)
