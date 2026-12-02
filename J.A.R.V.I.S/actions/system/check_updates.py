from __future__ import annotations
from core.outcome import done, failed

TOOL = {
    "name": "check_updates",
    "description": "Verifica atualizacoes do JarvisOS (manifest remoto ou status local).",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["check", "version"]},
        },
    },
    "handler": "handler",
    "tier": "core",
    "risk": "safe",
}


def handler(action: str = "check", **_):
    try:
        from core import updater
        if action == "version":
            return done("check_updates", version=updater.read_version())
        return done("check_updates", **updater.check_for_updates())
    except Exception as e:
        return failed("check_updates", reason=type(e).__name__, detail=str(e)[:200])
