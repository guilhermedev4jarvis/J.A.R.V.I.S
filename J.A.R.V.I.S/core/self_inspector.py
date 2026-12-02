"""Session-ephemeral capability scanner → jarvis_abilitys.json (deleted on exit)."""
from __future__ import annotations

import importlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ABILITY_FILE = ROOT / "jarvis_abilitys.json"


def _try_import(mod: str) -> bool:
    try:
        importlib.import_module(mod)
        return True
    except Exception:
        return False


def _scan_actions() -> list[str]:
    names = []
    actions = ROOT / "actions"
    if not actions.is_dir():
        return names
    for p in actions.rglob("*.py"):
        if p.name.startswith("_") or p.name == "__init__.py":
            continue
        rel = p.relative_to(actions).with_suffix("").as_posix().replace("/", ".")
        names.append(rel)
    return sorted(names)


def _hardware() -> dict[str, Any]:
    out: dict[str, Any] = {
        "microphone": False,
        "webcam": False,
        "network": False,
        "ollama": False,
        "native_brain_dll": False,
    }
    try:
        import sounddevice as sd
        devs = sd.query_devices()
        out["microphone"] = any(int(d.get("max_input_channels") or 0) > 0 for d in devs)
        out["speakers"] = any(int(d.get("max_output_channels") or 0) > 0 for d in devs)
    except Exception:
        out["microphone"] = sys.platform.startswith("win")  # winmm may still work
    try:
        import urllib.request
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=0.6)
        out["ollama"] = True
    except Exception:
        out["ollama"] = False
    try:
        import socket
        socket.create_connection(("1.1.1.1", 53), timeout=0.5).close()
        out["network"] = True
    except Exception:
        out["network"] = False
    try:
        from native_brain.compile_brain import lib_path
        out["native_brain_dll"] = lib_path().is_file()
    except Exception:
        import platform
        suffix = ".dll" if platform.system() == "Windows" else (
            ".dylib" if platform.system() == "Darwin" else ".so"
        )
        out["native_brain_dll"] = (ROOT / "native_brain" / f"jarvis_brain{suffix}").is_file()
    try:
        import cv2  # type: ignore
        cam = cv2.VideoCapture(0)
        out["webcam"] = bool(cam is not None and cam.isOpened())
        if cam is not None:
            cam.release()
    except Exception:
        out["webcam"] = False
    return out


def _libs() -> dict[str, bool]:
    return {
        "numpy": _try_import("numpy"),
        "PyQt6": _try_import("PyQt6"),
        "sounddevice": _try_import("sounddevice"),
        "psutil": _try_import("psutil"),
        "openai": _try_import("openai"),
    }


def scan_and_write() -> dict[str, Any]:
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "pid": os.getpid(),
        "actions": _scan_actions(),
        "action_count": 0,
        "hardware": _hardware(),
        "libraries": _libs(),
        "modules": {
            "native_brain": (ROOT / "native_brain").is_dir(),
            "server_pwa": (ROOT / "server" / "app.py").is_file(),
            "mcp_cpp_ai": (ROOT / "mcp_servers" / "cpp_ai_mcp_server.py").is_file(),
        },
    }
    report["action_count"] = len(report["actions"])
    ABILITY_FILE.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report


def read_abilities() -> dict[str, Any]:
    if not ABILITY_FILE.is_file():
        return scan_and_write()
    try:
        return json.loads(ABILITY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return scan_and_write()


def destroy_abilities() -> bool:
    try:
        if ABILITY_FILE.is_file():
            ABILITY_FILE.unlink()
            return True
    except Exception:
        return False
    return False


def abilities_prompt_block() -> str:
    """Dynamic capability block for LLM — never static claims."""
    a = read_abilities()
    hw = a.get("hardware") or {}
    lines = [
        "Capacidades detectadas NESTA sessão (jarvis_abilitys.json):",
        f"- Actions indexadas: {a.get('action_count', 0)}",
        f"- Microfone: {'sim' if hw.get('microphone') else 'nao'}",
        f"- Webcam: {'sim' if hw.get('webcam') else 'nao'}",
        f"- Rede: {'sim' if hw.get('network') else 'nao'}",
        f"- Ollama local: {'sim' if hw.get('ollama') else 'nao'}",
        f"- Cérebro C++: {'sim' if hw.get('native_brain_dll') else 'nao'}",
        "Não invente capacidades fora desta lista.",
    ]
    return "\n".join(lines)
