"""Action: engenheiro_noturno."""
from __future__ import annotations
from core.outcome import failed

def engenheiro_noturno(parameters=None, player=None, session_memory=None, **ctx):
    try:
        from ._engenheiro_noturno_impl import run
        return run(parameters, player=player, session_memory=session_memory, **ctx)
    except Exception as e:
        return failed("engenheiro_noturno", f"impl error: {e}")

TOOL = {
    "name": "engenheiro_noturno",
    "description": ("Diagnóstico noturno: pytest, dependency_health, limpeza de temporários, relatório Telegram. "
    "Agenda 02:30 ou execução imediata."),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "enum": ["run_now", "start_scheduler", "stop_scheduler", "status"]},
            "text": {"type": "STRING"},
            "topic": {"type": "STRING"},
            "query": {"type": "STRING"},
            "value": {"type": "STRING"},
            "name": {"type": "STRING"},
            "mac": {"type": "STRING"},
            "path": {"type": "STRING"},
            "details": {"type": "STRING"},
        },
        "required": [],
    },
    "handler": engenheiro_noturno,
    "tier": "core",
    "risk": "review",
}


def retrain_native_brain() -> dict:
    """Nightly: retrain MLP + hot-reload jarvis_brain.dll weights."""
    import subprocess, sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    train = root / "native_brain" / "train_brain.py"
    report = {"ok": False}
    if not train.is_file():
        return {"ok": False, "reason": "train_brain.py missing"}
    try:
        r = subprocess.run([sys.executable, str(train)], cwd=str(root), capture_output=True, text=True, timeout=600)
        report["train_code"] = r.returncode
        report["train_tail"] = (r.stdout or "")[-500:]
        report["ok"] = r.returncode == 0
    except Exception as e:
        report["error"] = type(e).__name__
        return report
    try:
        from native_brain.bridge import get_brain
        report["reload"] = get_brain().reload()
    except Exception as e:
        report["reload_error"] = type(e).__name__
    return report
