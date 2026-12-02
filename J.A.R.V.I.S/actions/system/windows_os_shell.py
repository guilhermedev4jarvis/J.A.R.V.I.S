"""Windows OS shell: game mode, apps (Fortnite/Minecraft/Opera/Code/Codex), power, explorer."""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
from pathlib import Path
from typing import Any

from core.outcome import done, failed, ask

def _run(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    kw: dict[str, Any] = {"capture_output": True, "text": True, "timeout": timeout, "check": False}
    if platform.system() == "Windows":
        kw["creationflags"] = 0x08000000
    return subprocess.run(args, **kw)


def _ollama_stop_model() -> str:
    model = os.getenv("LLM_MODEL") or "jarvis-os-coder"
    if not shutil.which("ollama"):
        return "ollama ausente"
    r = _run(["ollama", "stop", model], 60)
    return f"VRAM liberada (stop {model})." if r.returncode == 0 else (r.stderr or r.stdout or "stop enviado")[:200]


def _ollama_warmup() -> str:
    model = os.getenv("LLM_MODEL") or "jarvis-os-coder"
    if not shutil.which("ollama"):
        return "ollama ausente"
    try:
        _run(["ollama", "serve"], 2)
    except Exception:
        pass
    # pull into VRAM via generate keep_alive
    body = '{"model":"%s","prompt":"ok","keep_alive":-1,"stream":false}' % model
    r = _run(["curl", "-s", "http://127.0.0.1:11434/api/generate", "-d", body], 120)
    return "Modelo recarregado na RTX 4050." if r.returncode == 0 else "Warmup solicitado."


def _start_explorer() -> None:
    windir = os.environ.get("WINDIR", r"C:\Windows")
    subprocess.Popen([str(Path(windir) / "explorer.exe")])


def _high_performance() -> None:
    # Windows high performance power scheme GUID
    _run(["powercfg", "/setactive", "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"], 10)


def _launch_fortnite() -> str:
    # Epic protocol or common paths
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "com.epicgames.launcher://apps/Fortnite?action=launch&silent=true"])
        return "Fortnite (Epic) solicitado."
    except Exception as e:
        return f"Falha Fortnite: {e}"


def _launch_minecraft() -> str:
    try:
        subprocess.Popen(["cmd", "/c", "start", "", "minecraft:"])
        return "Minecraft Bedrock solicitado."
    except Exception as e:
        return f"Falha Minecraft: {e}"


def _launch_opera() -> str:
    for c in (
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Opera GX\opera.exe"),
        os.path.expandvars(r"%PROGRAMFILES%\Opera GX\opera.exe"),
        shutil.which("opera"),
    ):
        if c and Path(c).is_file():
            subprocess.Popen([c])
            return "Opera GX iniciado."
    subprocess.Popen(["cmd", "/c", "start", "", "opera:"])
    return "Opera solicitado via protocolo."


def _launch_code() -> str:
    if shutil.which("code"):
        subprocess.Popen(["code"])
        return "VS Code iniciado."
    return "VS Code não encontrado no PATH."


def _launch_codex() -> str:
    cmd = shutil.which("codex-local") or shutil.which("codex")
    if cmd:
        subprocess.Popen(["cmd", "/c", "start", "cmd", "/k", cmd])
        return "Codex CLI aberto."
    return "Codex CLI não instalado (npm i -g @openai/codex)."


def handler(parameters=None, **_ctx):
    p = dict(parameters or {})
    action = str(p.get("action") or "status").strip().lower()
    app = str(p.get("app") or p.get("game") or "").strip().lower()

    try:
        if action in ("game_mode", "modo_jogo", "enter_game"):
            msg = [_ollama_stop_model()]
            _start_explorer()
            _high_performance()
            if app in ("fortnite", "fn"):
                msg.append(_launch_fortnite())
            elif app in ("minecraft", "mc"):
                msg.append(_launch_minecraft())
            elif app in ("opera", "opera_gx"):
                msg.append(_launch_opera())
            return done("windows_os_shell", message=" ".join(msg), mode="game")

        if action in ("exit_game", "voltar_jarvisos", "leave_game"):
            msg = _ollama_warmup()
            return done("windows_os_shell", message=msg + " Retornando ao JarvisOS.", mode="jarvisos")

        if action in ("open", "launch"):
            if app in ("fortnite", "fn"):
                return done("windows_os_shell", message=_launch_fortnite())
            if app in ("minecraft", "mc"):
                return done("windows_os_shell", message=_launch_minecraft())
            if app in ("opera", "opera_gx"):
                return done("windows_os_shell", message=_launch_opera())
            if app in ("code", "vscode"):
                return done("windows_os_shell", message=_launch_code())
            if app in ("codex", "codex_cli"):
                return done("windows_os_shell", message=_launch_codex())
            return failed("windows_os_shell", f"App desconhecido: {app}")

        if action == "explorer":
            _start_explorer()
            return done("windows_os_shell", message="Explorer iniciado.")

        if action in ("power_high", "high_performance"):
            _high_performance()
            return done("windows_os_shell", message="Plano Alto Desempenho ativo.")

        if action == "vram_free":
            return done("windows_os_shell", message=_ollama_stop_model())

        if action == "vram_load":
            return done("windows_os_shell", message=_ollama_warmup())

        return ask("windows_os_shell", "Use action=game_mode|exit_game|open|explorer|vram_free|vram_load.")
    except Exception as e:
        return failed("windows_os_shell", f"{type(e).__name__}: {e}")


TOOL = {
    "name": "windows_os_shell",
    "description": (
        "Controle Windows: modo jogo (libera VRAM RTX 4050, Alto Desempenho, Fortnite/Minecraft), "
        "Opera GX, VS Code, Codex CLI, explorer, liberar/recarregar modelo Ollama."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
            "app": {"type": "string", "description": "fortnite|minecraft|opera|code|codex"},
        },
        "required": [],
    },
    "handler": handler,
    "tier": "core",
    "risk": "review",
}
