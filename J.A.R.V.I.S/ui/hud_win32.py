"""Win32 layered + click-through helpers for transparent HUD (Windows only)."""
from __future__ import annotations

import sys
from typing import Any

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000
GWL_EXSTYLE = -20


def apply_click_through(hwnd: int, enabled: bool = True) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if enabled:
            style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
        else:
            style = (style | WS_EX_LAYERED | WS_EX_TOOLWINDOW) & ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        return True
    except Exception:
        return False


def set_layered_alpha(hwnd: int, alpha: int = 220) -> bool:
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes
        user32 = ctypes.windll.user32
        LWA_ALPHA = 0x2
        user32.SetLayeredWindowAttributes(hwnd, 0, int(alpha) & 0xFF, LWA_ALPHA)
        return True
    except Exception:
        return False


def qt_enable_overlay_flags(window: Any) -> None:
    """Apply frameless / stay-on-top / tool / translucent if Qt window."""
    try:
        from PyQt6.QtCore import Qt
        window.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput  # global pass-through when desired
        )
        window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        window.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    except Exception:
        try:
            from PyQt6.QtCore import Qt
            window.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
                | Qt.WindowType.Tool
            )
            window.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        except Exception:
            pass
