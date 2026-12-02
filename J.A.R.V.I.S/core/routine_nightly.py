"""Rotina noturna 03:00 — compactação, limpeza, pytest, briefing."""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def run_nightly_pipeline() -> dict[str, Any]:
    report: dict[str, Any] = {"ts": time.time(), "steps": {}}
    # 1 memory compact
    try:
        from memory import memory_compactor  # type: ignore
        if hasattr(memory_compactor, "run"):
            report["steps"]["memory_compactor"] = memory_compactor.run()
        else:
            report["steps"]["memory_compactor"] = "noop"
    except Exception as e:
        report["steps"]["memory_compactor"] = f"skip:{type(e).__name__}"
    # 2 disk / downloads
    for mod in ("actions.system.limpeza_profunda_disco", "actions.system._mover_downloads_impl"):
        try:
            import importlib
            m = importlib.import_module(mod)
            if hasattr(m, "run"):
                report["steps"][mod] = m.run({})
                break
        except Exception as e:
            report["steps"][mod] = f"skip:{type(e).__name__}"
    # 3 pytest health
    try:
        r = subprocess.run(
            [sys.executable, "-m", "pytest", str(ROOT / "tests"), "-q", "--tb=no"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=600,
        )
        report["steps"]["pytest"] = {"code": r.returncode, "tail": (r.stdout or "")[-500:]}
    except Exception as e:
        report["steps"]["pytest"] = f"skip:{type(e).__name__}"
    # 4 morning briefing json
    briefing = {"weather": None, "system": "ok", "notes": []}
    try:
        from actions.system import weather_report  # type: ignore
        if hasattr(weather_report, "run"):
            briefing["weather"] = weather_report.run({})
    except Exception:
        pass
    out = ROOT / "memory" / "briefing_matinal.json"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"briefing": briefing, "nightly": report}, ensure_ascii=False, indent=2), encoding="utf-8")
        report["briefing_path"] = str(out)
    except Exception as e:
        report["briefing_error"] = type(e).__name__
    return report


def seconds_until_hour(hour: int = 3) -> float:
    import datetime as dt
    now = dt.datetime.now()
    target = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if target <= now:
        target += dt.timedelta(days=1)
    return (target - now).total_seconds()
