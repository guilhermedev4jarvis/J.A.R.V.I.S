from __future__ import annotations
"""JarvisOS HUD overlays — mode badge, game button, F2 control center binding."""

import os
from typing import Any, Callable, Optional

def current_mode_label() -> tuple[str, str]:
    """Return (label, stylesheet_color_hint)."""
    mode = "offline"
    try:
        from core.control_center import load
        mode = (load().get("operation_mode") or "offline").lower()
    except Exception:
        mode = "offline" if os.getenv("JARVIS_OFFLINE", "1") == "1" else "online"
    if mode == "online":
        return "[ ONLINE • GEMINI API ]", "#ffb300"
    return "[ OFFLINE • QWEN 2.5 CODER (RTX 4050) ]", "#00e5ff"


def toggle_mode() -> str:
    try:
        from actions.ai_core.switch_operation_mode import handler
        from core.control_center import load
        cur = (load().get("operation_mode") or "offline").lower()
        target = "online" if cur != "online" else "offline"
        return str(handler(parameters={"action": target}))
    except Exception as e:
        return f"error:{e}"


def open_game_mode(app: str = "") -> str:
    try:
        from actions.system.windows_os_shell import handler
        return str(handler(parameters={"action": "game_mode", "app": app}))
    except Exception as e:
        return f"error:{e}"


def telemetry_snapshot() -> dict[str, Any]:
    try:
        from actions.system.hw_telemetry import collect
        return collect()
    except Exception as e:
        return {"error": type(e).__name__}


def control_center_config() -> dict[str, Any]:
    try:
        from core.control_center import load
        return load()
    except Exception:
        return {}

def _apply_win32_overlay(window) -> None:
    try:
        from ui.hud_win32 import qt_enable_overlay_flags, apply_click_through
        qt_enable_overlay_flags(window)
        hwnd = int(window.winId()) if hasattr(window, "winId") else 0
        # Default: not fully transparent to input so radial menu works;
        # enable click-through on pure canvas layers via apply_click_through(hwnd, True)
        apply_click_through(hwnd, enabled=False)
    except Exception:
        pass

