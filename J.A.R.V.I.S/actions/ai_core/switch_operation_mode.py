"""Hot-swap offline (Qwen/Ollama) <-> online (Gemini) on Windows JarvisOS."""
from __future__ import annotations

import os
from core.outcome import done, failed, ask

TOOL = {
    "name": "switch_operation_mode",
<<<<<<< HEAD
    "description": "Alterna modo offline (jarvis-os-coder/RTX4050) e online (Gemini API).",
=======
    "description": "Alterna operação local do núcleo nativo e serviços online opcionais.",
>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "description": "offline|online|status|toggle"},
            "gemini_api_key": {"type": "string"},
        },
        "required": [],
    },
    "handler": None,
    "tier": "core",
    "risk": "safe",
}


def _internet_ok() -> bool:
    try:
        from core.network_fallback import internet_reachable
        return bool(internet_reachable())
    except Exception:
        import socket
        try:
            socket.create_connection(("8.8.8.8", 53), timeout=1.2).close()
            return True
        except OSError:
            return False


def _has_gemini_key() -> bool:
    if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip():
        return True
    try:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / "config" / "api_keys.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        return bool(data.get("gemini_api_key") or data.get("api_key"))
    except Exception:
        return False


def _store_key(key: str) -> None:
    key = (key or "").strip()
    if not key:
        return
    try:
        import json
        from pathlib import Path
        p = Path(__file__).resolve().parents[2] / "config" / "api_keys.json"
        data = {}
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
        data["gemini_api_key"] = key
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        os.chmod(p, 0o600)
    except Exception:
        pass


def _apply(mode: str) -> None:
    if mode == "offline":
        os.environ["JARVIS_OFFLINE"] = "1"
        os.environ["JARVIS_FORCE_LOCAL"] = "1"
<<<<<<< HEAD
        os.environ.setdefault("LLM_MODEL", "jarvis-os-coder")
        os.environ["OPENAI_BASE_URL"] = "http://127.0.0.1:11434/v1"
=======
>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
        try:
            from actions.ai_core._offline_impl import set_offline
            set_offline(True)
        except Exception:
            pass
        try:
            from core import network_fallback as nf
            if hasattr(nf, "set_force_local"):
                nf.set_force_local(True)
        except Exception:
            pass
    else:
        os.environ["JARVIS_OFFLINE"] = "0"
        os.environ["JARVIS_FORCE_LOCAL"] = "0"
        try:
            from actions.ai_core._offline_impl import set_offline
            set_offline(False)
        except Exception:
            pass
        try:
            from core import network_fallback as nf
            if hasattr(nf, "set_force_local"):
                nf.set_force_local(False)
        except Exception:
            pass


def handler(parameters=None, **_ctx):
    p = dict(parameters or {})
    action = str(p.get("action") or "status").strip().lower()
    key = str(p.get("gemini_api_key") or "").strip()
    try:
        from core.control_center import load, set_operation_mode
    except Exception:
        load = lambda: {"operation_mode": "offline"}
        set_operation_mode = lambda m: {"operation_mode": m}

    current = (load().get("operation_mode") or "offline").lower()
    if action == "status":
        return done("switch_operation_mode", mode=current, has_key=_has_gemini_key(), internet=_internet_ok())
    if action == "toggle":
        action = "online" if current != "online" else "offline"
    if action == "online":
        if key:
            _store_key(key)
        if not _has_gemini_key() and not key:
            return ask("switch_operation_mode", "Chave Gemini ausente. Informe no Control Center (F2).")
        if not _internet_ok():
            return failed("switch_operation_mode", "Sem internet — mantendo offline.")
        _apply("online")
        set_operation_mode("online")
        return done("switch_operation_mode", mode="online",
                    message="Modo online ativado. Sistemas transferidos para a API do Gemini.",
                    spoken="Modo online ativado. Sistemas transferidos para a API do Gemini.")
    if action == "offline":
        _apply("offline")
        set_operation_mode("offline")
        return done("switch_operation_mode", mode="offline",
<<<<<<< HEAD
                    message="Modo offline ativado. Operando 100% localmente na RTX 4050 com Qwen 2.5 Coder.",
                    spoken="Modo offline ativado. Operando 100% localmente na RTX 4050 com Qwen 2.5 Coder.")
=======
                    message="Modo offline ativado. Operando pelo núcleo nativo local, sem serviço de LLM externo.",
                    spoken="Modo offline ativado. Operando pelo núcleo nativo local, sem serviço de LLM externo.")
>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
    return failed("switch_operation_mode", f"Ação inválida: {action}")


TOOL["handler"] = handler
