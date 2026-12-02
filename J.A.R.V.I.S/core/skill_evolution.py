"""Autonomous skill creation → sandbox validate → retrain native brain."""
from __future__ import annotations

import re
import textwrap
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def propose_skill(name: str, description: str, code_body: str) -> dict[str, Any]:
    safe = re.sub(r"[^a-z0-9_]", "_", (name or "nova_skill").lower())[:48]
    domain = ROOT / "actions" / "misc"
    domain.mkdir(parents=True, exist_ok=True)
    path = domain / f"{safe}.py"
    module = textwrap.dedent(f'''\
        from __future__ import annotations
        from core.outcome import done, failed

        TOOL = {{
            "name": "{safe}",
            "description": """{description.replace('"', "'")}""",
            "parameters": {{"type": "object", "properties": {{}}}},
            "handler": "handler",
            "tier": "core",
            "risk": "review",
        }}

        def handler(**params):
            try:
        {textwrap.indent(code_body or "return done('" + safe + "', ok=True)", "        ")}
            except Exception as e:
                return failed("{safe}", reason=type(e).__name__, detail=str(e)[:200])
    ''')
    # sandbox validate syntax
    try:
        compile(module, str(path), "exec")
    except SyntaxError as e:
        return {"ok": False, "error": f"syntax: {e}"}
    path.write_text(module, encoding="utf-8")
    retrain = {}
    try:
        from native_brain.bridge import get_brain
        import subprocess, sys
        r = subprocess.run(
            [sys.executable, str(ROOT / "native_brain" / "train_brain.py")],
            cwd=str(ROOT), capture_output=True, text=True, timeout=600,
        )
        retrain = {"code": r.returncode, "reload": get_brain().reload()}
    except Exception as e:
        retrain = {"error": type(e).__name__}
    return {"ok": True, "path": str(path), "name": safe, "retrain": retrain}
