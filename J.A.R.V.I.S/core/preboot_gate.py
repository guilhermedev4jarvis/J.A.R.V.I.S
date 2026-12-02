import os
from pathlib import Path
from typing import Dict, Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def run_preboot_gate() -> Dict[str, Any]:
    """
    Valida apenas os componentes essenciais do núcleo local (C++ native_brain e estrutura).
    NUNCA bloqueia a inicialização por ausência de GEMINI_API_KEY ou OPENAI_API_KEY.
    """
    cpp_ready = False
    build_info = {}

    try:
        from native_brain.compile_brain import ensure_compiled
        build_info = ensure_compiled(force=False)
        cpp_ready = True
    except Exception as exc:
        build_info = {"status": "fallback_python", "error": str(exc)}

    gemini_configured = bool(os.environ.get("GEMINI_API_KEY", "").strip())

    return {
        "gate_passed": True,
        "offline_sovereign": True,
        "native_cpp_ready": cpp_ready,
        "native_build": build_info,
        "gemini_mode": "on_demand_only",
        "gemini_key_present": gemini_configured,
    }


def require_api_key_at_boot() -> bool:
    return False
