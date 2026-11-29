"""Ponte segura entre o runtime principal e clientes PWA via WebSocket.

O runtime continua pertencendo a main.app.JarvisLive. Este módulo apenas
registra a instância ativa e distribui eventos; não cria outro LLM/sessão.
"""
from __future__ import annotations

import asyncio
import concurrent.futures
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any

_runtime: Any = None
_loop: asyncio.AbstractEventLoop | None = None
_clients: dict[Any, asyncio.Queue] = {}
_clients_lock = threading.RLock()
_pending_confirmation: dict[str, Any] | None = None
_active_action_waiter: "ActionWaiter | None" = None
_confirm_wrapped = False


@dataclass
class ActionWaiter:
    action: str
    confirmation_id: str = ""
    decision: concurrent.futures.Future = field(default_factory=concurrent.futures.Future)
    result: concurrent.futures.Future = field(default_factory=concurrent.futures.Future)


def register_runtime(runtime: Any, loop: asyncio.AbstractEventLoop | None = None) -> None:
    global _runtime, _loop
    _runtime = runtime
    _loop = loop or getattr(runtime, "_loop", None)


def get_runtime() -> Any:
    return _runtime


def get_loop() -> asyncio.AbstractEventLoop | None:
    return _loop


def _queue_event(event: dict) -> None:
    with _clients_lock:
        targets = list(_clients.values())
    for q in targets:
        try:
            q.put_nowait(dict(event))
        except asyncio.QueueFull:
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
            try:
                q.put_nowait(dict(event))
            except asyncio.QueueFull:
                pass


def publish(event: dict | str, **payload: Any) -> None:
    """Thread-safe best-effort broadcast; event payloads must be JSON-safe."""
    if isinstance(event, str):
        data = {"type": event, **payload}
    else:
        data = dict(event)
    loop = _loop
    if loop is None or loop.is_closed():
        return
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is loop:
        _queue_event(data)
    else:
        try:
            loop.call_soon_threadsafe(_queue_event, data)
        except RuntimeError:
            pass


async def add_client(websocket: Any) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=48)
    with _clients_lock:
        _clients[websocket] = q
    return q


def remove_client(websocket: Any) -> None:
    with _clients_lock:
        _clients.pop(websocket, None)


def client_count() -> int:
    with _clients_lock:
        return len(_clients)


def current_confirmation() -> dict | None:
    item = _pending_confirmation
    return dict(item) if item else None


def install_confirmation_bridge(ui: Any) -> None:
    """Mirror core.confirm UI prompts to PWA and allow ID-bound remote response."""
    global _pending_confirmation, _confirm_wrapped
    try:
        from core import confirm
    except Exception as exc:
        print(f"[REMOTE] Confirmação remota indisponível: {exc}", flush=True)
        return

    original_show = getattr(ui, "show_confirm", None)
    original_hide = getattr(ui, "hide_confirm", None)
    original_log = getattr(ui, "write_log", None)

    def show(title: str, detail: str) -> None:
        global _pending_confirmation
        if callable(original_show):
            original_show(title, detail)
        item = {
            "id": uuid.uuid4().hex,
            "title": str(title)[:180],
            "detail": str(detail)[:700],
        }
        _pending_confirmation = item
        publish({"type": "confirmation_pending", **item})

    def hide() -> None:
        global _pending_confirmation
        old = _pending_confirmation
        _pending_confirmation = None
        if callable(original_hide):
            original_hide()
        publish({"type": "confirmation_closed", "id": (old or {}).get("id", "")})

    def log(message: str) -> None:
        if callable(original_log):
            original_log(message)

    # Re-bind the same core gate. Desktop buttons still work; PWA mirrors it.
    confirm.bind(show=show, hide=hide, log=log)

    if not _confirm_wrapped:
        original_resolve = confirm.resolve

        def resolve(accepted: bool) -> None:
            waiter = _active_action_waiter
            if waiter is not None and not waiter.decision.done():
                try:
                    waiter.decision.set_result(bool(accepted))
                except Exception:
                    pass
            original_resolve(accepted)

        confirm.resolve = resolve
        _confirm_wrapped = True


def arm_action_waiter(action: str) -> ActionWaiter:
    global _active_action_waiter
    if _active_action_waiter is not None and not _active_action_waiter.decision.done():
        raise RuntimeError("Já existe uma ação aguardando aprovação humana.")
    waiter = ActionWaiter(action=action)
    _active_action_waiter = waiter
    return waiter


def finish_action_waiter(waiter: ActionWaiter) -> None:
    global _active_action_waiter
    if _active_action_waiter is waiter:
        _active_action_waiter = None


def resolve_remote_confirmation(confirmation_id: str, accepted: bool) -> bool:
    item = _pending_confirmation
    if not item or item.get("id") != str(confirmation_id):
        return False
    try:
        from core import confirm
        confirm.resolve(bool(accepted))
        return True
    except Exception:
        return False
