"""Action: executar — abre o diálogo Executar (Win+R) e roda o comando."""
from __future__ import annotations

import platform
import re
import time
from typing import Any, Optional

from core.outcome import ask, done, failed, unverified

_OS = platform.system()


def _require_pyautogui():
    try:
        import pyautogui
        pyautogui.FAILSAFE = True
        pyautogui.PAUSE = 0.05
        return pyautogui
    except ImportError as exc:
        raise RuntimeError(
            "pyautogui nao esta instalado. Execute: pip install pyautogui"
        ) from exc


def _clean_command(raw: str) -> str:
    """Extrai só o comando útil (remove 'executar', 'run', etc.)."""
    text = str(raw or "").strip()
    if not text:
        return ""
    # Remove prefixos comuns que o modelo/usuário podem falar
    text = re.sub(
        r"^(executar|execute|roda|rode|abre|abra|run|abrir)\s+",
        "",
        text,
        flags=re.I,
    ).strip()
    return text


def _run_via_shell_execute(command: str) -> tuple[bool, str]:
    """Fallback robusto no Windows: ShellExecute (equivalente ao Run)."""
    if _OS != "Windows":
        return False, "ShellExecute so funciona no Windows"
    try:
        import ctypes
        # ShellExecuteW(hwnd, operation, file, params, dir, show)
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, "open", command, None, None, 1
        )
        # Retorno > 32 = sucesso
        if rc > 32:
            return True, "shell_execute"
        return False, f"ShellExecute retornou codigo {rc}"
    except Exception as exc:
        return False, str(exc)


def _run_via_win_r(command: str) -> tuple[bool, str]:
    """Simula Win+R → digita comando → Enter (como você pediu)."""
    try:
        pyautogui = _require_pyautogui()
    except RuntimeError as exc:
        return False, str(exc)

    try:
        # Abre o diálogo Executar
        pyautogui.hotkey("win", "r")
        time.sleep(0.35)

        # Garante campo limpo
        pyautogui.hotkey("ctrl", "a")
        time.sleep(0.05)
        pyautogui.press("backspace")
        time.sleep(0.05)

        # Digita o comando (typewrite lida bem com ASCII; para unicode usamos write)
        try:
            pyautogui.write(command, interval=0.02)
        except Exception:
            pyautogui.typewrite(command, interval=0.03)

        time.sleep(0.12)
        pyautogui.press("enter")
        return True, "win_r"
    except Exception as exc:
        return False, str(exc)


def handler(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
    **ctx: Any,
) -> str:
    p = dict(parameters or {})

    command = (
        p.get("command")
        or p.get("cmd")
        or p.get("query")
        or p.get("text")
        or ""
    )
    command = _clean_command(str(command))

    if not command:
        return ask(
            "executar",
            "Qual comando do Executar (Win+R) voce quer rodar? Ex: joy.cpl, ms-settings:, notepad, control",
        )

    # Bloqueio mínimo de coisas obviamente perigosas no diálogo Run
    dangerous = re.compile(
        r"(format\s|del\s+/|rm\s+-rf|shutdown\s+/[srf]|reg\s+delete|diskpart)",
        re.I,
    )
    if dangerous.search(command):
        return failed(
            "executar",
            "comando bloqueado por seguranca (parece destrutivo). Use powershell_cmd com confirmacao se precisar.",
            command=command[:80],
        )

    method = str(p.get("method") or "auto").strip().lower()
    # method: auto | win_r | shell

    used = None
    detail = ""

    if method in ("win_r", "win+r", "run_dialog", "auto"):
        ok, detail = _run_via_win_r(command)
        if ok:
            used = "win_r"
        elif method != "auto":
            return failed("executar", detail, command=command, method="win_r")

    if used is None and _OS == "Windows":
        ok, detail = _run_via_shell_execute(command)
        if ok:
            used = "shell_execute"
        else:
            return failed(
                "executar",
                f"falhou Win+R e ShellExecute: {detail}",
                command=command,
            )

    if used is None:
        return failed(
            "executar",
            "so implementado para Windows (Win+R / ShellExecute).",
            command=command,
            platform=_OS,
        )

    # Não dá para verificar com 100% se o app abriu (ex: joy.cpl abre painel).
    # Por isso usamos unverified quando não há confirmação visual.
    return unverified(
        "executar",
        f"comando enviado via {used}",
        command=command,
        method=used,
    )


TOOL = {
    "name": "executar",
    "description": (
        "Abre o dialogo Executar do Windows (Win+R), digita o comando e pressiona Enter. "
        "Use quando o usuario disser 'Executar ...', 'abre pelo Run', ou pedir comandos "
        "como joy.cpl, ms-settings:, control, notepad, calc, regedit, etc. "
        "Parametro principal: command."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "command": {
                "type": "STRING",
                "description": "Comando do Win+R. Ex: joy.cpl, ms-settings:display, notepad, control",
            },
            "cmd": {"type": "STRING"},
            "query": {"type": "STRING"},
            "text": {"type": "STRING"},
            "method": {
                "type": "STRING",
                "description": "auto | win_r | shell. Padrao: auto (tenta Win+R, depois ShellExecute).",
            },
        },
        "required": [],
    },
    "handler": handler,
    "tier": "core",
    "risk": "system",
}