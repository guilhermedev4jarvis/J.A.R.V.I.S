from __future__ import annotations
from core.outcome import done, failed

TOOL = {
    "name": "app_audio_mixer",
    "description": "Ducking de áudio Windows (pycaw): abaixa apps ao ouvir Jarvis e restaura após TTS.",
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["duck", "restore"]},
            "ratio": {"type": "number", "description": "Fração do volume ao duck (default 0.15)"},
        },
        "required": ["action"],
    },
    "handler": "handler",
    "tier": "core",
    "risk": "safe",
}


def handler(action: str = "duck", ratio: float = 0.15, **_):
    try:
        from actions.system import _app_audio_mixer_impl as impl
        if action == "duck":
            return done("app_audio_mixer", **impl.duck(ratio))
        if action == "restore":
            return done("app_audio_mixer", **impl.restore())
        return failed("app_audio_mixer", reason="action_invalida")
    except Exception as e:
        return failed("app_audio_mixer", reason=type(e).__name__)
