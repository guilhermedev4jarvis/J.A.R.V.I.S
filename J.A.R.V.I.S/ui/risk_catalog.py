"""Risk tiers for UI — reads core.risk_policy / capabilities cache."""
from __future__ import annotations

from typing import Any


def tools_with_risk() -> list[dict[str, Any]]:
    try:
        from core.risk_policy import catalog_for_ui
        return catalog_for_ui()
    except Exception:
        return []


def risk_summary() -> dict[str, int]:
    rows = tools_with_risk()
    out = {"safe": 0, "review": 0, "destructive": 0, "critical": 0}
    for r in rows:
        k = str(r.get("risk") or "review")
        out[k] = out.get(k, 0) + 1
    return out
