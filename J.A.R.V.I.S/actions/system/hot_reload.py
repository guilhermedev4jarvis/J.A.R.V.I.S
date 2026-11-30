"""Safe project-wide hot reload for J.A.R.V.I.S.

Reloads imported Python modules in supported project areas, validates source
before execution, restores a module namespace if execution fails, refreshes the
active action registry, and requests a graceful Gemini tool-schema reconnect.
Qt widgets, the running entrypoint, audio transports and active model providers
are deliberately marked restart-required: importlib.reload cannot replace
already-created objects or safely rebuild native/async resources.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import os
import sys
import threading
import traceback
from pathlib import Path
from types import ModuleType
from typing import Any

from core.outcome import done, failed, ask

_BASE = Path(__file__).resolve().parents[2]
_ROOTS = {
    "actions": _BASE / "actions",
    "plugins": _BASE / "plugins",
    "core": _BASE / "core",
    "providers": _BASE / "providers",
    "memory": _BASE / "memory",
    "config": _BASE / "config",
    "dashboard": _BASE / "dashboard",
    "ui": _BASE / "ui",
    "main": _BASE / "main",
}
_RELOAD_LOCK = threading.RLock()

# These modules own live objects, event loops, Qt classes, native audio streams
# or the active provider connection. Reloading their definitions cannot update
# existing instances and can corrupt the running process.
_RESTART_PREFIXES = (
    "main", "ui", "providers", "core.gemini", "core.tts",
    "core.audio_devices", "core.hotkey", "core.action_loader",
    "core.plugin_loader", "core.async", "core.runtime",
)
_RESTART_EXACT = {"main", "__main__"}


def _module_path(module: ModuleType) -> Path | None:
    raw = getattr(module, "__file__", None)
    if not raw:
        return None
    try:
        return Path(raw).resolve()
    except Exception:
        return None


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root.resolve())
        return True
    except Exception:
        return False


def _area_for_path(path: Path) -> str | None:
    for area, root in _ROOTS.items():
        if _inside(path, root):
            return area
    return None


def _restart_reason(modname: str) -> str | None:
    if modname in _RESTART_EXACT:
        return "entrypoint/processo já inicializado"
    if any(modname == prefix or modname.startswith(prefix + ".")
           for prefix in _RESTART_PREFIXES):
        return "possui objetos/recursos ativos; requer reinício controlado"
    return None


def _validate(path: Path) -> str | None:
    try:
        source = path.read_text(encoding="utf-8-sig")
        ast.parse(source, filename=str(path))
        return None
    except Exception as exc:
        return f"{type(exc).__name__}: {exc}"


def _drop_pyc(path: Path) -> None:
    """Avoid timestamp/size cache collisions after rapid edits on Windows."""
    try:
        cached = Path(importlib.util.cache_from_source(str(path)))
        if cached.exists():
            cached.unlink()
    except Exception:
        pass


def _reload_module(modname: str, module: ModuleType) -> tuple[bool, str]:
    path = _module_path(module)
    if path is None or not path.is_file():
        return False, "módulo sem arquivo-fonte Python"
    syntax_error = _validate(path)
    if syntax_error:
        return False, f"sintaxe inválida: {syntax_error}"

    # importlib.reload mutates the existing module dictionary. Keep a snapshot
    # so a failed execution does not leave half of the old module overwritten.
    snapshot = module.__dict__.copy()
    try:
        _drop_pyc(path)
        importlib.invalidate_caches()
        importlib.reload(module)
        return True, "reloaded"
    except Exception as exc:
        try:
            module.__dict__.clear()
            module.__dict__.update(snapshot)
            sys.modules[modname] = module
        except Exception:
            pass
        return False, f"{type(exc).__name__}: {exc}"


def _loaded_modules(areas: set[str]) -> list[tuple[str, ModuleType]]:
    found: list[tuple[str, ModuleType]] = []
    seen_objects: set[int] = set()
    for name, module in list(sys.modules.items()):
        if not isinstance(module, ModuleType) or id(module) in seen_objects:
            continue
        path = _module_path(module)
        if path is None:
            continue
        area = _area_for_path(path)
        if area in areas and path.suffix.lower() == ".py" and path.name != "__init__.py":
            found.append((name, module))
            seen_objects.add(id(module))
    # Helpers (_impl.py) first, then package modules/wrappers. This lets a
    # wrapper's `from helper import function` bind the refreshed function.
    def key(item):
        name, module = item
        path = _module_path(module) or Path(name)
        is_helper = path.stem.startswith("_")
        return (name.count("."), 0 if is_helper else 1, name.lower())
    return sorted(found, key=key)


def _source_counts(areas: set[str]) -> tuple[int, list[str]]:
    total = 0
    invalid: list[str] = []
    for area in areas:
        root = _ROOTS[area]
        if not root.is_dir():
            continue
        for path in root.rglob("*.py"):
            if path.name == "__init__.py" or any(
                part.startswith(".") or part == "__pycache__" for part in path.parts
            ):
                continue
            total += 1
            err = _validate(path)
            if err:
                invalid.append(f"{path.relative_to(_BASE)}: {err}")
    return total, invalid


def _refresh_live_action_registry(player) -> str:
    """Replace the live dispatch registry and rebuild the model tool schema."""
    live = getattr(player, "_jarvis_live", None) if player is not None else None
    if live is None:
        return "ações recarregadas no Python; sessão ativa não foi localizada (reinicie para aplicar)"
    try:
        from core.action_loader import discover_actions
        from main.app import TOOL_DECLARATIONS
        reserved = {tool["name"] for tool in TOOL_DECLARATIONS if isinstance(tool, dict) and tool.get("name")}
        registry = discover_actions(
            actions_dir=_ROOTS["actions"],
            reserved_names=reserved,
            logger=lambda message: print(f"[HotReload] {message}"),
        )
        # Atomic reference replacement: dispatchers already running finish with
        # their previous registry; subsequent calls use the new one.
        live._action_registry = registry
        try:
            from core.action_loader import set_live_registry
            set_live_registry(registry)
        except Exception:
            pass
        try:
            from core.anti_refusal import on_actions_changed
            on_actions_changed()
        except Exception:
            try:
                from core.capabilities import write_cache_from_registry
                write_cache_from_registry(registry)
            except Exception:
                pass
        live.request_reconnect(keep_context=True, reason="hot reload: registro de ações atualizado")
        return f"registro ativo atualizado ({len(registry.names())} ações); reconexão solicitada"
    except Exception as exc:
        return f"falha ao atualizar registro ativo: {type(exc).__name__}: {exc}"


def _parse_areas(action: str) -> set[str] | None:
    aliases = {
        "all": set(_ROOTS), "everything": set(_ROOTS), "full": set(_ROOTS),
        "project": set(_ROOTS), "tudo": set(_ROOTS),
        "runtime": {"actions", "plugins", "core", "memory", "config", "dashboard"},
        "actions": {"actions"}, "plugins": {"plugins"}, "core": {"core"},
        "providers": {"providers"}, "memory": {"memory"},
        "config": {"config"}, "dashboard": {"dashboard"},
        "ui": {"ui"}, "main": {"main"},
    }
    return aliases.get(action)


def _hot_reload_impl(parameters: dict | None = None, player=None) -> str:
    params = parameters or {}
    action = str(params.get("action") or "project").strip().lower()
    target = str(params.get("name") or params.get("module") or "").strip()

    with _RELOAD_LOCK:
        if action in ("list", "status", "imported"):
            rows = []
            for name, module in _loaded_modules(set(_ROOTS)):
                path = _module_path(module)
                reason = _restart_reason(name)
                rows.append(f"{name} [{_area_for_path(path) if path else '?'}]" + (f" — restart: {reason}" if reason else ""))
            return done("hot_reload", action="list", loaded=len(rows), modules="; ".join(rows[:80]) or "nenhum módulo do projeto carregado")

        if action in ("one", "module", "single") or target:
            if not target:
                return ask("hot_reload", "qual módulo deseja recarregar?", hint="name=actions.system.battery_integrity")
            target = target.removesuffix(".py").replace("/", ".").replace("\\", ".")
            if target.startswith("J.A.R.V.I.S."):
                target = target[len("J.A.R.V.I.S."):]
            if not any(target == area or target.startswith(area + ".") for area in _ROOTS):
                matches = [f"{area}.{target}" for area in _ROOTS if (_ROOTS[area] / (target.replace('.', '/') + '.py')).is_file()]
                if len(matches) == 1:
                    target = matches[0]
            reason = _restart_reason(target)
            if reason:
                return failed("hot_reload", f"{target}: {reason}; reinicie o JARVIS para aplicar")
            module = sys.modules.get(target)
            if module is None:
                return failed("hot_reload", f"módulo '{target}' não está carregado; use action=project para descoberta de ações")
            ok, result = _reload_module(target, module)
            if not ok:
                return failed("hot_reload", result, module=target)
            registry = _refresh_live_action_registry(player) if target.startswith("actions.") else "não necessário"
            return done("hot_reload", action="one", module=target, result=result, registry=registry)

        areas = _parse_areas(action)
        if areas is None:
            return ask("hot_reload", "qual escopo deseja recarregar?", options="project (tudo que é seguro), runtime, actions, plugins, core, memory, config, dashboard, providers, ui, main, one, list")

        total_sources, invalid_sources = _source_counts(areas)
        loaded = _loaded_modules(areas)
        reloaded: list[str] = []
        failures: list[str] = []
        deferred: list[str] = []
        for name, module in loaded:
            reason = _restart_reason(name)
            if reason:
                deferred.append(f"{name}: {reason}")
                continue
            ok, result = _reload_module(name, module)
            if ok:
                reloaded.append(name)
            else:
                failures.append(f"{name}: {result}")

        registry = "não necessário"
        if "actions" in areas:
            registry = _refresh_live_action_registry(player)

        return done(
            "hot_reload",
            action=action,
            source_files=total_sources,
            loaded_modules=len(loaded),
            reloaded=len(reloaded),
            reloaded_modules=", ".join(reloaded[:50]) + ("..." if len(reloaded) > 50 else ""),
            deferred_restart=len(deferred),
            restart_modules="; ".join(deferred[:30]) or "nenhum",
            failures=len(failures),
            errors="; ".join(failures[:12]) or "nenhum",
            syntax_errors=len(invalid_sources),
            syntax_details="; ".join(invalid_sources[:8]) or "nenhum",
            registry=registry,
            note="módulos não importados são descobertos na próxima inicialização; classes/objetos já instanciados e recursos nativos exigem reinício",
        )


def hot_reload(parameters: dict | None = None, player=None, **_ctx) -> str:
    """Runs in the action worker thread; never runs module reloads on Qt's UI thread."""
    try:
        return _hot_reload_impl(parameters, player=player)
    except Exception as exc:
        traceback.print_exc()
        return failed("hot_reload", f"erro inesperado: {type(exc).__name__}: {exc}")


TOOL = {
    "name": "hot_reload",
    "description": (
        "Safe project-wide hot reload. Default action=project scans all JARVIS areas, "
        "reloads imported safe Python modules, refreshes the live action registry, "
        "and requests a graceful session reconnect. Supports actions, plugins, core, "
        "memory, config, dashboard, providers, ui, main, runtime, one, list. "
        "Qt UI, entrypoint, active providers and native audio/event-loop modules are "
        "reported as restart-required rather than unsafely reloaded."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "project | runtime | actions | plugins | core | memory | config | dashboard | providers | ui | main | one | list"},
            "name": {"type": "STRING", "description": "Dotted module path for action=one, e.g. actions.system.battery_integrity"},
        },
        "required": [],
    },
    "handler": hot_reload,
    "tier": "core",
}
