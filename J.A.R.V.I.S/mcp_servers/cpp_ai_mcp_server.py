"""MCP server: native C++ brain management for Jarvis."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

_BASE = Path(__file__).resolve().parents[1]
if str(_BASE) not in sys.path:
    sys.path.insert(0, str(_BASE))

TOOLS = {
    "compile_native_brain": {
        "description": "Compila native_brain/jarvis_brain.cpp (-O3/O2) e valida a biblioteca.",
        "inputSchema": {
            "type": "object",
            "properties": {"force": {"type": "boolean", "default": True}},
        },
    },
    "train_native_brain": {
        "description": "Retreina brain_model.bin e faz hot-reload da biblioteca nativa.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    "benchmark_native_brain": {
        "description": "Benchmark de intent + entidades + latência em microssegundos.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "n": {"type": "integer", "default": 1000},
            },
        },
    },
    "inspect_brain_health": {
        "description": "Estatísticas do cérebro nativo (vocab, classes, anomalias, memória).",
        "inputSchema": {"type": "object", "properties": {}},
    },
}


def compile_native_brain(args: dict) -> dict:
    from native_brain.compile_brain import ensure_compiled
    force = bool(args.get("force", True))
    return ensure_compiled(force=force)


def train_native_brain(_args: dict) -> dict:
    import subprocess
    train = _BASE / "native_brain" / "train_brain.py"
    t0 = time.perf_counter()
    r = subprocess.run(
        [sys.executable, str(train)],
        cwd=str(_BASE),
        capture_output=True,
        text=True,
        timeout=900,
    )
    out = {
        "ok": r.returncode == 0,
        "code": r.returncode,
        "ms": round((time.perf_counter() - t0) * 1000, 1),
        "stdout_tail": (r.stdout or "")[-600:],
        "stderr_tail": (r.stderr or "")[-400:],
    }
    try:
        from native_brain.bridge import get_brain
        out["reload"] = get_brain().reload()
    except Exception as e:
        out["reload_error"] = type(e).__name__
    return out


def benchmark_native_brain(args: dict) -> dict:
    from native_brain.bridge import get_brain
    brain = get_brain()
    text = str(args.get("text") or "abrir configuracoes")
    n = int(args.get("n") or 1000)
    bench = brain.benchmark(text, n=n)
    label, conf = brain.predict(text)
    ents = brain.entities(text)
    # single-shot high-res
    t0 = time.perf_counter()
    brain.predict(text)
    us = (time.perf_counter() - t0) * 1_000_000
    return {
        **bench,
        "single_shot_us": round(us, 2),
        "intent": label,
        "confidence": conf,
        "entities": ents,
    }


def inspect_brain_health(_args: dict) -> dict:
    from native_brain.bridge import get_brain
    from native_brain.compile_brain import lib_path, needs_rebuild
    brain = get_brain()
    stats = brain.stats()
    sug, prior = brain.routine()
    return {
        "stats": stats,
        "lib_path": str(lib_path()),
        "lib_exists": lib_path().is_file(),
        "needs_rebuild": needs_rebuild(),
        "ready": brain.ready,
        "routine_suggestion": sug,
        "routine_prior": prior,
        "anomaly_idle": brain.anomaly(5, 20, 0.01, 0.01, 80, 40, 5, 45),
    }


HANDLERS = {
    "compile_native_brain": compile_native_brain,
    "train_native_brain": train_native_brain,
    "benchmark_native_brain": benchmark_native_brain,
    "inspect_brain_health": inspect_brain_health,
}


def main() -> None:
    try:
        from mcp_servers._mcp_stdio import serve
        serve(TOOLS, HANDLERS)
    except Exception:
        # minimal stdio loop
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                req = json.loads(line)
            except Exception:
                continue
            method = req.get("method") or req.get("name")
            params = req.get("params") or req.get("arguments") or {}
            if method in HANDLERS:
                result = HANDLERS[method](params if isinstance(params, dict) else {})
                print(json.dumps({"result": result}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
