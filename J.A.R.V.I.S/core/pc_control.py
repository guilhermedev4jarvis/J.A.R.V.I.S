"""High-level PC control API used by tools and fast_path."""
from __future__ import annotations

import subprocess
import sys
from typing import Any

_IS_WIN = sys.platform.startswith("win")


def _popen(cmd: list[str]) -> bool:
    try:
        kw: dict[str, Any] = {}
        if _IS_WIN:
            kw["creationflags"] = 0x08000000
        subprocess.Popen(cmd, **kw)
        return True
    except Exception:
        return False


def open_settings() -> dict[str, Any]:
    if _IS_WIN:
        if _popen(["cmd", "/c", "start", "", "ms-settings:"]):
            return {"ok": True, "opened": "ms-settings:"}
        if _popen(["explorer", "ms-settings:"]):
            return {"ok": True, "opened": "explorer-ms-settings"}
    return {"ok": False}


def open_explorer(path: str | None = None) -> dict[str, Any]:
    if _IS_WIN:
        cmd = ["explorer", path] if path else ["explorer"]
        return {"ok": _popen(cmd)}
    return {"ok": False}


def open_url(url: str) -> dict[str, Any]:
    if _IS_WIN:
        return {"ok": _popen(["cmd", "/c", "start", "", url])}
    return {"ok": False}


def open_app(name: str) -> dict[str, Any]:
    name = (name or "").lower().strip()
    apps = {
        "notepad": ["notepad.exe"],
        "calc": ["calc.exe"],
        "cmd": ["cmd.exe"],
        "powershell": ["powershell.exe"],
        "code": ["code"],
        "chrome": ["chrome"],
        "edge": ["msedge"],
        "firefox": ["firefox"],
        "taskmgr": ["taskmgr.exe"],
        "control": ["control.exe"],
    }
    cmd = apps.get(name, [name])
    if _IS_WIN:
        return {"ok": _popen(["cmd", "/c", "start", "", *cmd])}
    return {"ok": _popen(cmd)}


def lock_workstation() -> dict[str, Any]:
    if _IS_WIN:
        return {"ok": _popen(["rundll32.exe", "user32.dll,LockWorkStation"])}
    return {"ok": False}
