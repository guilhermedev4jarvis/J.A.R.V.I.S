"""Parallel multi-action protocol executor."""
from __future__ import annotations

import concurrent.futures
from typing import Any, Callable


def run_parallel(tasks: list[tuple[str, Callable[..., Any], dict]], *, max_workers: int = 4) -> dict[str, Any]:
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(fn, **(params or {})): name for name, fn, params in tasks}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                results[name] = {"ok": True, "result": fut.result()}
            except Exception as e:
                results[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    return results


def run_protocol(name: str, steps: list[dict[str, Any]]) -> dict[str, Any]:
    """steps: [{action_module, handler_name, params}] resolved dynamically."""
    tasks = []
    for i, step in enumerate(steps):
        mod_name = step.get("module") or step.get("action")
        handler_name = step.get("handler", "handler")
        params = step.get("params") or {}
        try:
            mod = __import__(mod_name, fromlist=[handler_name])
            fn = getattr(mod, handler_name)
            tasks.append((f"{i}:{mod_name}", fn, params if "parameters" in str(fn.__code__.co_varnames) else params))
        except Exception as e:
            tasks.append((f"{i}:{mod_name}", lambda e=e: (_ for _ in ()).throw(e), {}))
    # simplify: call with parameters=
    fixed = []
    for label, fn, params in tasks:
        def _wrap(fn=fn, params=params):
            try:
                return fn(parameters=params)
            except TypeError:
                return fn(**params)
        fixed.append((label, _wrap, {}))
    return {"protocol": name, "results": run_parallel(fixed)}
