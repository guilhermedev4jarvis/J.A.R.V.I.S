"""Política de risco ponta a ponta (TOOL risk → gate → UI).

Níveis:
  safe        — sem confirmação
  review      — confirmação leve (banner / remote confirm)
  destructive — owner gate / senha / biometria conforme configurado
  critical    — sempre owner gate
"""
from __future__ import annotations

from typing import Any, Optional

LEVELS = ("safe", "review", "destructive", "critical")
_RANK = {n: i for i, n in enumerate(LEVELS)}

# Nomes que forçam patamar mínimo mesmo se TOOL.risk estiver brando
_NAME_FLOOR: dict[str, str] = {
    "powershell_cmd": "destructive",
    "powershell_assist": "destructive",
    "shell": "destructive",
    "self_program": "destructive",
    "programacao": "review",  # escrever no projeto sobe no handler
    "file_manager": "review",
    "desktop_control": "review",
    "desktop_agent": "destructive",
    "computer_settings": "destructive",
    "send_message": "review",
    "hot_reload": "review",
}


def normalize_risk(value: str | None) -> str:
    v = (value or "review").strip().lower()
    if v in ("danger", "high", "write"):
        return "destructive"
    if v in ("low", "ok", "info"):
        return "safe"
    if v not in _RANK:
        return "review"
    return v


def risk_of_tool(name: str, registry: Any = None) -> str:
    n = (name or "").strip()
    base = "review"
    try:
        from core.action_loader import get_live_registry, resolve_tool_name
        reg = registry or get_live_registry()
        resolved = resolve_tool_name(n)
        if reg is not None and hasattr(reg, "risk_of"):
            base = reg.risk_of(resolved)
        n = resolved
    except Exception:
        pass
    base = normalize_risk(base)
    floor = normalize_risk(_NAME_FLOOR.get(n) or _NAME_FLOOR.get(name) or "safe")
    if _RANK[floor] > _RANK[base]:
        return floor
    return base


def requires_confirmation(name: str, args: dict | None = None) -> bool:
    r = risk_of_tool(name)
    if r in ("destructive", "critical"):
        return True
    if r == "review":
        # shell-ish args
        a = args or {}
        joined = " ".join(str(v) for v in a.values()).lower()
        if any(x in joined for x in ("rm ", "del ", "format", "shutdown", "reg delete")):
            return True
    return r != "safe"


def requires_owner_gate(name: str, args: dict | None = None) -> bool:
    return risk_of_tool(name) in ("destructive", "critical")


def ui_badge(name: str) -> dict:
    r = risk_of_tool(name)
    colors = {
        "safe": "#6a6a6a",
        "review": "#b0b0b0",
        "destructive": "#e8e8e8",
        "critical": "#ffffff",
    }
    return {"name": name, "risk": r, "color": colors.get(r, "#b0b0b0"), "confirm": r != "safe"}


def catalog_for_ui() -> list[dict]:
    try:
        from core.action_loader import get_live_registry
        reg = get_live_registry()
        if reg is not None and hasattr(reg, "list_for_ui"):
            rows = reg.list_for_ui()
            for row in rows:
                row["risk"] = normalize_risk(row.get("risk"))
                row["confirm"] = row["risk"] != "safe"
                row["badge"] = ui_badge(row["name"])
            return rows
    except Exception:
        pass
    try:
        from core.capabilities import get_catalog
        cat = get_catalog()
        return [
            {
                "name": c.name,
                "description": c.description[:200],
                "risk": normalize_risk(c.risk),
                "confirm": normalize_risk(c.risk) != "safe",
                "file": c.path,
                "badge": ui_badge(c.name),
            }
            for c in cat.items
        ]
    except Exception:
        return []
