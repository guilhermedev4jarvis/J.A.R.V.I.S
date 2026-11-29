"""Pool de missões locais em segundo plano, exposto como Action do J.A.R.V.I.S.

Este executor paraleliza skills existentes e permitidas. Não cria sub-LLMs nem
atribui autonomia financeira/administrativa a agentes; ações sensíveis ficam
fora da allowlist e continuam sujeitas aos gates do runtime.
"""
from __future__ import annotations

import concurrent.futures
import threading
import time
import uuid
from typing import Any, Callable

from core.outcome import done, failed, ask

_MAX_WORKERS = 3
_ALLOWED_TOOLS = {
    "web_search", "deep_research", "local_doc_rag", "resumo_pdf_contrato",
    "briefing_matinal_contexto", "auditor_cftv_anomalias", "action_analytics",
    "mestre_feynman", "meeting_brief",
}
_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=_MAX_WORKERS, thread_name_prefix="jarvis-mission")
_LOCK = threading.RLock()
_JOBS: dict[str, dict[str, Any]] = {}


def submit_mission(name: str, fn: Callable[[], Any]) -> str:
    mission_id = uuid.uuid4().hex[:12]
    record = {"id": mission_id, "name": name, "status": "queued", "created_at": time.time(),
              "started_at": None, "finished_at": None, "result": None, "error": None, "future": None}
    with _LOCK:
        _JOBS[mission_id] = record

    def run():
        with _LOCK:
            record["status"] = "running"
            record["started_at"] = time.time()
        try:
            result = fn()
            with _LOCK:
                record["status"] = "done"
                record["result"] = str(result or "Concluído.")[:3000]
                record["finished_at"] = time.time()
            return result
        except Exception as exc:
            with _LOCK:
                record["status"] = "failed"
                record["error"] = f"{type(exc).__name__}: {str(exc)[:500]}"
                record["finished_at"] = time.time()
            raise

    with _LOCK:
        # Keep recent history bounded; completed records are historical metadata.
        completed = [k for k, v in _JOBS.items() if v.get("status") in {"done", "failed", "cancelled"}]
        for old in completed[:-100]:
            _JOBS.pop(old, None)
        future = _POOL.submit(run)
        record["future"] = future
    return mission_id


def list_missions() -> list[dict]:
    with _LOCK:
        items = sorted(_JOBS.values(), key=lambda x: x.get("created_at", 0), reverse=True)
        return [{k: v for k, v in item.items() if k != "future"} for item in items[:40]]


def cancel_mission(mission_id: str) -> bool:
    with _LOCK:
        item = _JOBS.get(str(mission_id))
        if not item or item.get("status") != "queued":
            return False
        future = item.get("future")
        if future and future.cancel():
            item["status"] = "cancelled"
            item["finished_at"] = time.time()
            return True
    return False


def swarm_executor(parameters: dict | None = None, player: Any = None,
                   session_memory: Any = None, **ctx: Any) -> str:
    params = dict(parameters or {})
    action = str(params.get("action") or "submit").lower()
    if action in {"list", "status"}:
        return done("swarm_executor", "Missões em segundo plano.", {"missions": list_missions()})
    if action == "cancel":
        mission_id = str(params.get("mission_id") or "")
        return done("swarm_executor", "Missão cancelada." if cancel_mission(mission_id)
                    else "A missão não existe, já iniciou ou não pode ser cancelada.",
                    {"mission_id": mission_id})
    if action != "submit":
        return failed("swarm_executor", "Ação inválida. Use submit, list/status ou cancel.")

    tool_name = str(params.get("tool_name") or "").strip()
    tool_params = params.get("tool_parameters") or {}
    if tool_name not in _ALLOWED_TOOLS:
        return failed("swarm_executor", f"Skill não autorizada para execução autônoma: {tool_name or '(vazia)'}.")
    if not isinstance(tool_params, dict):
        return failed("swarm_executor", "tool_parameters precisa ser um objeto JSON.")
    runtime = getattr(player, "_jarvis_live", None) if player is not None else None
    if runtime is None or not getattr(runtime, "_action_registry", None):
        return failed("swarm_executor", "Runtime principal ou registro de ações indisponível.")

    # Run an existing, allowlisted action with the same registry/context as the main app.
    def invoke():
        context = {"player": player, "speak": getattr(runtime, "speak", None),
                   "response": None, "session_memory": session_memory}
        return runtime._action_registry.run(tool_name, dict(tool_params), context)

    try:
        mission_id = submit_mission(tool_name, invoke)
        return done("swarm_executor", f"Missão enviada para execução em segundo plano: {mission_id}.",
                    {"mission_id": mission_id, "tool_name": tool_name})
    except Exception as exc:
        return failed("swarm_executor", f"Não foi possível iniciar a missão: {type(exc).__name__}")


TOOL = {
    "name": "swarm_executor",
    "description": (
        "Executa tarefas longas de pesquisa, RAG, briefing ou análise em um pool paralelo. "
        "Use action=submit com tool_name e tool_parameters; action=list para consultar missões; "
        "action=cancel para cancelar tarefa ainda na fila. Apenas skills de leitura/pesquisa permitidas."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["submit", "list", "status", "cancel"]},
            "tool_name": {"type": "STRING", "enum": sorted(_ALLOWED_TOOLS)},
            "tool_parameters": {"type": "OBJECT", "description": "Parâmetros da skill permitida."},
            "mission_id": {"type": "STRING"},
        },
        "required": ["action"],
    },
    "handler": swarm_executor,
    "tier": "extra",
    "risk": "safe",
}
