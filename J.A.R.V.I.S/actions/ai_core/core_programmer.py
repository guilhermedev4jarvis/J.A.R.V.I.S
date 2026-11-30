"""Action de programação nativa conectada ao core.live_coder e visão de tela."""
from __future__ import annotations

from typing import Any, Optional
from core.outcome import done, failed


def core_programmer(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
) -> str:
    from core.live_coder import live_coder

    params = parameters or {}
    name = str(params.get("name") or "").strip().replace(".py", "")
    spec = str(params.get("spec") or "").strip()
    target_dir = str(params.get("target_dir") or "actions/ai_core").strip()
    use_screen = bool(params.get("use_screen_context", True))

    if not name or not spec:
        return failed("core_programmer", reason="informe 'name' e 'spec' do código")

    res = live_coder.build_and_deploy_action(
        name=name,
        spec=spec,
        target_dir=target_dir,
        use_screen_context=use_screen,
    )
    if not res.get("ok"):
        return failed("core_programmer", reason=str(res.get("error")))

    return done(
        "core_programmer",
        note=f"arquivo={res['path']} hot_reload={res['hot_reloaded']}",
    )


TOOL = {
    "name": "core_programmer",
    "description": (
        "Programa, valida em sandbox, corrige erros e implanta novos módulos ou actions no JARVIS "
        "usando o motor nativo do core (com suporte a ler o código que está na tela agora)."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "name": {
                "type": "STRING",
                "description": "Nome do arquivo/módulo Python (sem .py), ex: 'monitor_cripto'.",
            },
            "spec": {
                "type": "STRING",
                "description": "Especificação detalhada do que o código deve fazer.",
            },
            "target_dir": {
                "type": "STRING",
                "description": "Pasta destino (padrão: 'actions/ai_core' ou 'core').",
            },
            "use_screen_context": {
                "type": "BOOLEAN",
                "description": "Se True, envia o frame atual da tela junto para contexto.",
            },
        },
        "required": ["name", "spec"],
    },
    "handler": core_programmer,
    "risk": "review",
}
