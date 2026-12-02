"""Deterministic PC control routing — executes WITHOUT LLM when intent is clear.

Portuguese + English. Returns structured dict; dispatch_fast_path runs the action.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from datetime import datetime
from typing import Any, Optional

_IS_WIN = sys.platform.startswith("win")


def _ok(tool: str, **params) -> dict[str, Any]:
    return {
        "fast_path": True,
        "action": tool,
        "params": params,
        "latency_ms": 0.0,
    }


def _norm(text: str) -> str:
    t = (text or "").strip().lower()
    # strip accents lightly for matching
    for a, b in (
        ("á", "a"), ("à", "a"), ("ã", "a"), ("â", "a"),
        ("é", "e"), ("ê", "e"), ("í", "i"), ("ó", "o"), ("ô", "o"), ("õ", "o"),
        ("ú", "u"), ("ç", "c"),
    ):
        t = t.replace(a, b)
    return t


# ---------------------------------------------------------------------------
# Intent matchers
# ---------------------------------------------------------------------------

<<<<<<< HEAD
=======

# ---------------------------------------------------------------------------
# Native neural brain (C++ DLL / Python fallback)
# ---------------------------------------------------------------------------
_BRAIN_HIGH = 0.85
_BRAIN_MID = 0.50

def _neural_route(text: str, t0: float) -> Optional[dict[str, Any]]:
    try:
        from native_brain.bridge import get_brain
        brain = get_brain()
        if not brain.ready:
            return None
        label, conf = brain.predict(text)
        if not label or conf < _BRAIN_MID:
            # low confidence — silent fallthrough to regex / LLM
            try:
                from pathlib import Path
                import json, time as _t
                log = Path(__file__).resolve().parents[1] / "memory" / "audit" / "brain_low_conf.jsonl"
                log.parent.mkdir(parents=True, exist_ok=True)
                with open(log, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"ts": _t.time(), "text": text, "label": label, "conf": conf}, ensure_ascii=False) + "\n")
            except Exception:
                pass
            return None
        # Parse label forms: "computer_settings:open_settings" | "action:name" | "pc_control:open_app:chrome"
        parts = label.split(":")
        params: dict[str, Any] = {"neural_conf": round(float(conf), 4), "neural_label": label}
        if conf >= _BRAIN_HIGH:
            params["neural_execute"] = True
        else:
            params["neural_confirm"] = True  # mid band — still route but mark confirm
        if len(parts) >= 2 and parts[0] == "computer_settings":
            return {"fast_path": True, "action": "computer_settings", "params": {**params, "action": parts[1]},
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if len(parts) >= 2 and parts[0] == "pc_control":
            if parts[1] == "open_app" and len(parts) >= 3:
                return {"fast_path": True, "action": "pc_control", "params": {**params, "action": "open_app", "app": parts[2]},
                        "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
            return {"fast_path": True, "action": "pc_control", "params": {**params, "action": parts[1]},
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if len(parts) >= 2 and parts[0] == "switch_mode":
            return {"fast_path": True, "action": "switch_mode", "params": {**params, "mode": parts[1]},
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if label == "status_time" or parts[0] == "status_time":
            return {"fast_path": True, "action": "status_time", "params": params,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if parts[0] == "disk_space_analyzer":
            return {"fast_path": True, "action": "disk_space_analyzer", "params": {**params, "action": parts[1] if len(parts)>1 else "analyze"},
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if parts[0] == "house_map":
            return {"fast_path": True, "action": "house_map", "params": {**params, "action": parts[1] if len(parts)>1 else "summary"},
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        if parts[0] == "action" and len(parts) >= 2:
            return {"fast_path": True, "action": parts[1], "params": params,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2)}
        return None
    except Exception:
        return None


>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
def try_fast_path(utterance: str) -> Optional[dict[str, Any]]:
    text = (utterance or "").strip()
    if not text or len(text) > 200:
        return None
    t0 = time.perf_counter()
<<<<<<< HEAD
=======
    # --- Native C++/MLP brain (sub-ms when DLL loaded) ---
    neural = _neural_route(text, t0)
    if neural is not None:
        return neural
>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
    n = _norm(text)

    def finish(d: dict[str, Any]) -> dict[str, Any]:
        d["latency_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return d

    # --- Settings / Control Panel ---
    if re.search(r"\b(abrir|abre|abrir as|mostra|mostrar|open)\b.*\b(configuracoes|configuracao|settings|config)\b", n) \
       or re.search(r"\b(configuracoes|settings)\s+(do\s+)?(windows|sistema)\b", n) \
       or n in ("configuracoes", "settings", "abrir configuracoes", "open settings"):
        return finish(_ok("computer_settings", action="open_settings"))

    if re.search(r"\b(painel\s+de\s+controle|control\s+panel)\b", n):
        return finish(_ok("pc_control", action="control_panel"))

    # --- Explorer / files ---
    if re.search(r"\b(abrir|abre|open)\b.*\b(explorer|explorador|arquivos|pasta)\b", n) \
       or re.search(r"\b(explorador\s+de\s+arquivos|file\s+explorer)\b", n):
        return finish(_ok("computer_settings", action="file_explorer"))

    # --- Task manager ---
    if re.search(r"\b(gerenciador\s+de\s+tarefas|task\s*manager)\b", n):
        return finish(_ok("computer_settings", action="task_manager"))

    # --- Run dialog ---
    if re.search(r"\b(executar|run\s+dialog|janela\s+executar)\b", n) and "python" not in n:
        return finish(_ok("computer_settings", action="open_run"))

    # --- Browser ---
    if re.search(r"\b(abrir|abre|open)\b.*\b(navegador|browser|chrome|edge|firefox)\b", n) \
       or re.search(r"\b(abrir|abre)\s+(o\s+)?(google|youtube|internet)\b", n):
        app = "chrome"
        if "edge" in n:
            app = "msedge"
        elif "firefox" in n:
            app = "firefox"
        elif "youtube" in n:
            return finish(_ok("pc_control", action="open_url", url="https://www.youtube.com"))
        elif "google" in n and "chrome" not in n:
            return finish(_ok("pc_control", action="open_url", url="https://www.google.com"))
        return finish(_ok("pc_control", action="open_app", app=app))

    # --- Notepad / calc / cmd / terminal ---
    if re.search(r"\b(bloco\s+de\s+notas|notepad)\b", n):
        return finish(_ok("pc_control", action="open_app", app="notepad"))
    if re.search(r"\b(calculadora|calculator)\b", n):
        return finish(_ok("pc_control", action="open_app", app="calc"))
    if re.search(r"\b(prompt\s+de\s+comando|cmd\.exe|\bcmd\b)\b", n) and "powershell" not in n:
        return finish(_ok("pc_control", action="open_app", app="cmd"))
    if re.search(r"\b(powershell|terminal\s+do\s+windows|windows\s+terminal)\b", n):
        return finish(_ok("pc_control", action="open_app", app="powershell"))

    # --- VS Code ---
    if re.search(r"\b(vs\s*code|visual\s+studio\s+code|abrir\s+o\s+codigo)\b", n):
        return finish(_ok("pc_control", action="open_app", app="code"))

    # --- Volume / mute ---
    if re.search(r"\b(mute|mutar|silenciar|sem\s+som)\b", n):
        return finish(_ok("computer_settings", action="mute"))
    if re.search(r"\b(desmutar|ativar\s+som|unmute)\b", n):
        return finish(_ok("computer_settings", action="unmute"))
    if re.search(r"\b(aumenta|sobe|mais).*\b(volume|som)\b|\b(volume|som).*\b(aumenta|sobe|mais)\b", n):
        return finish(_ok("computer_settings", action="volume_up"))
    if re.search(r"\b(diminui|abaixa|menos).*\b(volume|som)\b|\b(volume|som).*\b(diminui|abaixa|menos)\b", n):
        return finish(_ok("computer_settings", action="volume_down"))

    # --- Brightness ---
    if re.search(r"\b(aumenta|sobe|mais).*\b(brilho)\b|\b(brilho).*\b(aumenta|sobe|mais)\b", n):
        return finish(_ok("computer_settings", action="brightness_up"))
    if re.search(r"\b(diminui|abaixa|menos).*\b(brilho)\b|\b(brilho).*\b(diminui|abaixa|menos)\b", n):
        return finish(_ok("computer_settings", action="brightness_down"))

    # --- Lock ---
    if re.search(r"\b(bloquear\s+(o\s+)?(pc|windows|tela)|lock\s+(pc|workstation|screen))\b", n):
        return finish(_ok("computer_settings", action="lock_screen"))

    # --- Screenshot ---
    if re.search(r"\b(print|screenshot|captura\s+de\s+tela|tirar\s+print)\b", n):
        return finish(_ok("computer_settings", action="screenshot"))

    # --- Time ---
    if re.search(r"\b(que\s+horas|hora\s+atual|what\s+time)\b", n):
        return finish(_ok("status_time"))

    # --- Game mode / online offline (existing) ---
    if re.search(r"\b(modo\s+online|usar\s+gemini|modo\s+nuvem)\b", n):
        return finish(_ok("switch_mode", mode="online"))
    if re.search(r"\b(modo\s+offline|usar\s+qwen|modo\s+local)\b", n):
        return finish(_ok("switch_mode", mode="offline"))
    if re.search(r"\b(modo\s+jogo|game\s+mode)\b", n):
        return finish(_ok("windows_os_shell", action="game_mode"))
    if re.search(r"\b(voltar\s+para\s+o\s+jarvisos|sair\s+do\s+modo\s+jogo)\b", n):
        return finish(_ok("windows_os_shell", action="exit_game_mode"))
    if re.search(r"\b(fortnite)\b", n):
        return finish(_ok("windows_os_shell", action="open_fortnite"))
    if re.search(r"\b(minecraft)\b", n):
        return finish(_ok("windows_os_shell", action="open_minecraft"))

<<<<<<< HEAD
=======
    # --- Protocols / swarm ---
    if re.search(r"\b(protocolo\s+de\s+foco|modo\s+casa\s+segura|iniciar\s+protocolo)\b", n):
        return finish(_ok("protocol_run", name="foco" if "foco" in n else "casa_segura"))

>>>>>>> 836dbd58e8d1fccd6dc5ff1ec06b1bbb74b56c62
    # --- Updates ---
    if re.search(r"\b(verificar|checar|buscar)\s+atualizac", n) or re.search(r"\b(update|atualizacao do jarvis)\b", n):
        return finish(_ok("check_updates", action="check"))

    # --- Disk / house (existing) ---
    if re.search(r"\b(espaco\s+livre|analise\s+o\s+espaco|raio-?x\s+de\s+disco|ocupando\s+mais\s+espaco)\b", n):
        return finish(_ok("disk_space_analyzer", action="analyze"))
    if re.search(r"\b(mapa\s+da\s+casa|metros\s+quadrados|planta\s+da\s+casa)\b", n):
        return finish(_ok("house_map", action="summary"))

    return None


def try_open_settings_from_text(text: str) -> bool:
    m = try_fast_path(text or "")
    if not m:
        return False
    if m.get("action") == "computer_settings" and (m.get("params") or {}).get("action") == "open_settings":
        dispatch_fast_path(m, execute=True)
        return True
    return False


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _win_start(target: str, *args: str) -> bool:
    """Start a Windows app/URI without blocking."""
    try:
        if _IS_WIN:
            # start "" target args
            cmd = ["cmd", "/c", "start", "", target, *args]
            subprocess.Popen(cmd, creationflags=0x08000000)
            return True
        subprocess.Popen([target, *args])
        return True
    except Exception:
        return False


def _run_computer_settings(action: str, params: dict | None = None) -> Any:
    from actions.system import computer_settings as cs
    params = dict(params or {})
    params.setdefault("action", action)
    # Prefer function API
    if hasattr(cs, "computer_settings"):
        return cs.computer_settings(action=action, **{k: v for k, v in params.items() if k != "action"})
    if hasattr(cs, "handler"):
        return cs.handler(parameters=params)
    # Direct map
    fn = getattr(cs, "ACTION_MAP", {}).get(action)
    if callable(fn):
        fn()
        return {"ok": True, "action": action}
    raise RuntimeError(f"computer_settings cannot run action={action}")


def _run_pc_control(action: str, params: dict) -> dict[str, Any]:
    if action == "open_settings" or action == "settings":
        _run_computer_settings("open_settings")
        return {"ok": True, "did": "open_settings"}
    if action == "control_panel":
        _win_start("control.exe")
        return {"ok": True, "did": "control_panel"}
    if action == "open_url":
        url = params.get("url") or "https://www.google.com"
        _win_start(url)
        return {"ok": True, "did": "open_url", "url": url}
    if action == "open_app":
        app = (params.get("app") or "").strip().lower()
        mapping = {
            "notepad": "notepad.exe",
            "calc": "calc.exe",
            "cmd": "cmd.exe",
            "powershell": "powershell.exe",
            "code": "code",
            "chrome": "chrome",
            "msedge": "msedge",
            "firefox": "firefox",
            "explorer": "explorer.exe",
        }
        exe = mapping.get(app, app)
        # URI apps
        if app in ("chrome", "msedge", "firefox", "code"):
            if not _win_start(exe):
                _win_start(exe + ".exe")
        else:
            _win_start(exe)
        return {"ok": True, "did": "open_app", "app": app}
    return {"ok": False, "reason": f"unknown pc_control action {action}"}


def dispatch_fast_path(match: dict[str, Any], *, execute: bool = True) -> Any:
    """Execute a match from try_fast_path."""
    if not match:
        return None
    if not execute:
        return match
    action = match.get("action") or ""
    params = dict(match.get("params") or {})

    if action == "status_time":
        now = datetime.now().strftime("%H:%M")
        return {"ok": True, "time": now, "spoken": f"Agora são {now}"}

    if action == "computer_settings":
        sub = params.get("action") or "open_settings"
        try:
            result = _run_computer_settings(sub, params)
            return result
        except Exception as e:
            # Hard fallback for settings/explorer
            if sub == "open_settings":
                _win_start("ms-settings:")
                return {"ok": True, "fallback": "ms-settings", "error": type(e).__name__}
            if sub == "file_explorer":
                _win_start("explorer")
                return {"ok": True, "fallback": "explorer"}
            return {"ok": False, "error": str(e)}

    if action == "pc_control":
        return _run_pc_control(params.get("action") or "", params)

    if action == "switch_mode":
        try:
            from actions.ai_core.switch_operation_mode import handler
            return handler(parameters={"mode": params.get("mode", "offline")})
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if action == "windows_os_shell":
        try:
            from actions.system.windows_os_shell import handler
            return handler(parameters=params)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if action == "disk_space_analyzer":
        try:
            from actions.system.disk_space_analyzer import handler as _d
            return _d(parameters=params)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if action == "check_updates":
        try:
            from core import updater
            return updater.check_for_updates()
        except Exception as e:
            return {"ok": False, "error": str(e)}

    if action == "house_map":
        try:
            from actions.smarthome.house_map_action import handler as _h
            return _h(parameters=params)
        except Exception as e:
            return {"ok": False, "error": str(e)}

    return {"ok": False, "reason": f"unhandled action {action}"}


def handle_utterance(utterance: str, *, execute: bool = True) -> Optional[dict[str, Any]]:
    """One-shot: match + execute. Primary entry for skill_router / main."""
    m = try_fast_path(utterance)
    if not m:
        return None
    result = dispatch_fast_path(m, execute=execute)
    if isinstance(result, dict):
        result["fast_path"] = True
        result["match"] = m
        return result
    return {"fast_path": True, "match": m, "result": result}
