"""Action canônica de programação + listagem de capacidades.

Domínio código/skills: use SEMPRE esta tool (aliases legados apontam para cá).
mode=list lê core.capabilities (actions/ + registry + cache).
mode=criar gera action e dispara hot-reload do registry sem reiniciar o processo.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from core.outcome import ask, done, failed


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "sim", "on"}


def _list_capabilities(filter_q: str = "") -> str:
    try:
        from core.capabilities import get_catalog, write_cache, build_catalog
    except Exception as e:
        return failed("programacao", f"core.capabilities indisponível: {e}")

    # Prefer live rebuild when registry exists
    try:
        from core.action_loader import get_live_registry
        if get_live_registry() is not None:
            cat = build_catalog(prefer_registry=True)
            try:
                write_cache(cat)
            except Exception:
                pass
        else:
            cat = get_catalog(use_cache=True)
    except Exception:
        cat = get_catalog(use_cache=True)

    fq = (filter_q or "").strip()
    if fq:
        body = cat.flat_list(filter_q=fq)
        count = 0 if body.startswith("(") else body.count("\n") + 1
        return done(
            "programacao",
            mode="list",
            count=count,
            filter=fq,
            capabilities=body,
            message=f"Filtro {fq!r}:\n{body}",
        )

    summary = cat.summary(max_per_category=14)
    return done(
        "programacao",
        mode="list",
        count=len(cat.items),
        categories=len(cat.by_category()),
        summary=summary,
        message=f"Base actions/ + registry ({len(cat.items)} tools):\n\n{summary}",
    )


def _hot_reload_actions(player=None) -> str:
    """Refresh action registry + capabilities cache; request session reconnect if possible."""
    msgs = []
    try:
        from core.action_loader import reload_actions, get_live_registry
        reg = reload_actions(logger=lambda m: msgs.append(m))
        msgs.append(f"registry={len(reg.names())}")
    except Exception as e:
        msgs.append(f"reload_actions: {type(e).__name__}: {e}")
        # fallback to legacy hot_reload action
        try:
            from actions.system.hot_reload import hot_reload as hr
            msgs.append(str(hr(parameters={"action": "actions"}, player=player))[:240])
        except Exception as e2:
            msgs.append(f"hot_reload fallback: {e2}")

    try:
        from core.anti_refusal import on_actions_changed
        on_actions_changed()
        msgs.append("capabilities_cache=ok")
    except Exception as e:
        msgs.append(f"cache: {e}")

    # Reconnect live session so Gemini gets new declarations
    live = None
    if player is not None:
        live = getattr(player, "_jarvis_live", None) or getattr(player, "jarvis", None)
    if live is None:
        try:
            from core.action_loader import get_live_registry
            # best-effort: some UIs stash live on registry
        except Exception:
            pass
    if live is not None and hasattr(live, "request_reconnect"):
        try:
            live.request_reconnect(keep_context=True, reason="programacao: actions atualizadas")
            msgs.append("reconnect=requested")
        except Exception as e:
            msgs.append(f"reconnect: {e}")
    else:
        msgs.append("reconnect=pending (sem sessão viva; tools Python já atualizadas)")

    return "; ".join(msgs)


def _dispatch_skill(params: dict, player=None, **ctx) -> str:
    try:
        from actions.ai_core.criador_skill_por_voz import criador_skill_por_voz
        result = criador_skill_por_voz(params, player=player, **ctx)
    except Exception:
        try:
            from actions.ai_core._criador_skill_por_voz_impl import run as _run
            result = _run(params, player=player, **ctx)
        except Exception as e2:
            return failed("programacao", f"criar skill: {e2}")

    # Always attempt registry refresh after create
    reload_info = _hot_reload_actions(player=player)
    return done(
        "programacao",
        mode="criar",
        result=str(result)[:1500],
        hot_reload=reload_info,
        message=f"{result}\n\n[hot-reload] {reload_info}",
    )


def _dispatch_code_studio(params: dict, **ctx) -> str:
    try:
        from actions.ai_core.code_studio import code_studio
        return code_studio(params, **ctx)
    except Exception as e:
        return failed("programacao", f"code_studio: {e}")


def _dispatch_self(params: dict, **ctx) -> str:
    try:
        from actions.ai_core._self_program_impl import self_program
        return self_program(params, **ctx)
    except Exception:
        try:
            from actions.ai_core.self_program import self_program as sp
            return sp(params, **ctx)
        except Exception as e2:
            return failed("programacao", f"self_program: {e2}")


def programacao(parameters=None, player=None, **ctx) -> str:
    params = dict(parameters or {})
    mode = str(
        params.get("mode") or params.get("action") or params.get("comando") or "help"
    ).strip().lower()
    goal = str(
        params.get("goal")
        or params.get("prompt")
        or params.get("description")
        or params.get("query")
        or params.get("text")
        or ""
    ).strip()

    if mode in ("help", "status", "ajuda"):
        return done(
            "programacao",
            canonical=True,
            domain="code",
            modes=[
                "list — lê actions/ + registry + cache",
                "criar — gera action e hot-reload",
                "inspect|propose — self_program",
                "dev|pipeline|forge — CodeEngine",
                "reload — só hot-reload do registry",
            ],
            tip="Canônico de código. Aliases code_studio/self_program/dev_agent apontam para cá.",
        )

    if mode in ("list", "capabilities", "listar", "tools", "capacidades"):
        return _list_capabilities(str(params.get("filter") or params.get("q") or goal))

    if mode in ("reload", "hot_reload", "refresh"):
        info = _hot_reload_actions(player=player)
        return done("programacao", mode="reload", detail=info, message=info)

    if mode in ("criar", "create", "skill", "nova_action", "gerar_action"):
        if not goal and not params.get("name"):
            return ask("programacao", "description?", hint="Descreva a action a criar.")
        p = dict(params)
        if goal and not p.get("description"):
            p["description"] = goal
        return _dispatch_skill(p, player=player, **ctx)

    if mode in ("inspect", "inspecionar", "propose", "improve", "melhorar", "self"):
        p = dict(params)
        if mode in ("inspect", "inspecionar"):
            p.setdefault("action", "inspect")
        elif mode in ("propose", "improve", "melhorar"):
            p.setdefault("action", "propose")
        else:
            p.setdefault("action", params.get("action") or "status")
        return _dispatch_self(p, **ctx)

    if mode in ("dev", "pipeline", "forge", "programador", "code", "implement"):
        p = dict(params)
        p["mode"] = "pipeline" if mode in ("dev", "programador", "code", "implement") else mode
        if goal and not p.get("goal"):
            p["goal"] = goal
        return _dispatch_code_studio(p, **ctx)

    if goal:
        p = dict(params)
        p["mode"] = "pipeline"
        p["goal"] = goal
        return _dispatch_code_studio(p, **ctx)

    return ask(
        "programacao",
        "mode?",
        hint="list|criar|inspect|propose|dev|pipeline|forge|reload|self|help",
    )


TOOL = {
    "name": "programacao",
    "description": (
        "Canônico de programação e capacidades do JARVIS. "
        "mode=list: lê a base actions/ (obrigatório antes de dizer que não pode). "
        "mode=criar: gera nova action e faz hot-reload do registry. "
        "mode=dev|pipeline|forge: CodeEngine. "
        "mode=inspect|propose: analisa módulos. "
        "Substitui code_studio, self_program, dev_agent, criador_skill_por_voz."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "mode": {"type": "STRING", "description": "list|criar|inspect|propose|dev|pipeline|forge|reload|self|help"},
            "action": {"type": "STRING"},
            "goal": {"type": "STRING"},
            "prompt": {"type": "STRING"},
            "description": {"type": "STRING"},
            "query": {"type": "STRING"},
            "path": {"type": "STRING"},
            "name": {"type": "STRING"},
            "category": {"type": "STRING"},
            "filter": {"type": "STRING"},
            "write": {"type": "STRING"},
            "run": {"type": "STRING"},
        },
        "required": [],
    },
    "handler": programacao,
    "tier": "core",
    "risk": "review",
}
