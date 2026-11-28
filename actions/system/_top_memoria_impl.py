"""Maiores consumidores de memória (RAM) e, opcionalmente, maiores arquivos em disco.

mode=ram (padrão): processos ordenados por uso de RAM (RSS em MB).
mode=disk: maiores arquivos em pastas do usuário (Downloads, Desktop, Temp, etc.).
mode=both: os dois relatórios.
"""
from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any, Iterable

from core.outcome import done, failed

try:
    import psutil
    _HAS = True
except ImportError:
    _HAS = False

_ACTION = "top_memoria"

# Pastas padrão para varredura de arquivos grandes (somente leitura).
_SKIP_DIR_NAMES = {
    "$recycle.bin", "system volume information", "windows", "program files",
    "program files (x86)", "programdata", "appdata", ".git", "node_modules",
    "__pycache__", ".cache", "cache",
}


def _fmt_mb(n: float) -> str:
    if n >= 1024:
        return f"{n/1024:.2f}GB"
    return f"{n:.0f}MB"


def _fmt_bytes(n: int) -> str:
    if n >= 1024 ** 3:
        return f"{n/(1024**3):.2f}GB"
    if n >= 1024 ** 2:
        return f"{n/(1024**2):.0f}MB"
    if n >= 1024:
        return f"{n/1024:.0f}KB"
    return f"{n}B"


def _top_ram_processes(limit: int = 12) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if not _HAS:
        return rows
    for proc in psutil.process_iter(["pid", "name", "memory_info", "memory_percent", "username"]):
        try:
            info = proc.info
            mi = info.get("memory_info")
            if mi is None:
                continue
            rss = int(getattr(mi, "rss", 0) or 0)
            if rss < 5 * 1024 * 1024:  # ignora < 5 MB
                continue
            rows.append({
                "pid": info.get("pid"),
                "name": (info.get("name") or "?")[:48],
                "rss_mb": round(rss / (1024 ** 2), 1),
                "mem_pct": round(float(info.get("memory_percent") or 0.0), 1),
                "user": (info.get("username") or "")[:32],
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    rows.sort(key=lambda r: r["rss_mb"], reverse=True)
    return rows[:limit]


def _default_scan_roots() -> list[Path]:
    roots: list[Path] = []
    home = Path.home()
    candidates = [
        home / "Downloads",
        home / "Desktop",
        home / "Documents",
        home / "Videos",
        home / "Pictures",
        home / "Music",
    ]
    if platform.system() == "Windows":
        local = os.environ.get("LOCALAPPDATA") or ""
        temp = os.environ.get("TEMP") or os.environ.get("TMP") or ""
        if local:
            candidates.append(Path(local) / "Temp")
        if temp:
            candidates.append(Path(temp))
        # pasta do usuário às vezes tem Downloads em outro idioma
        for name in ("Transferências", "Área de Trabalho", "Documentos"):
            candidates.append(home / name)
    else:
        candidates.append(Path("/tmp"))

    seen = set()
    for p in candidates:
        try:
            rp = p.resolve()
        except Exception:
            continue
        key = str(rp).lower()
        if key in seen or not rp.is_dir():
            continue
        seen.add(key)
        roots.append(rp)
    return roots


def _should_skip_dir(path: Path) -> bool:
    name = path.name.lower()
    if name in _SKIP_DIR_NAMES:
        return True
    if name.startswith(".") and name not in (".", ".."):
        # ainda entra em pastas do usuário ocultas leves; evita só caches óbvios
        if name in (".cache", ".npm", ".local"):
            return True
    return False


def _top_files(roots: Iterable[Path], limit: int = 15, min_mb: float = 50.0) -> list[dict[str, Any]]:
    """Varre em largura limitada: não segue infinitamente pastas profundas."""
    min_bytes = int(min_mb * 1024 * 1024)
    best: list[tuple[int, str]] = []  # (size, path)
    max_depth = 4
    max_files_seen = 80_000
    seen = 0

    for root in roots:
        try:
            base_depth = len(root.parts)
        except Exception:
            continue
        stack = [root]
        while stack:
            current = stack.pop()
            try:
                with os.scandir(current) as it:
                    for entry in it:
                        if seen >= max_files_seen:
                            break
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_dir(follow_symlinks=False):
                                p = Path(entry.path)
                                if _should_skip_dir(p):
                                    continue
                                if len(p.parts) - base_depth >= max_depth:
                                    continue
                                stack.append(p)
                            elif entry.is_file(follow_symlinks=False):
                                seen += 1
                                try:
                                    size = entry.stat(follow_symlinks=False).st_size
                                except OSError:
                                    continue
                                if size < min_bytes:
                                    continue
                                best.append((size, entry.path))
                                if len(best) > limit * 4:
                                    best.sort(key=lambda x: x[0], reverse=True)
                                    best = best[:limit]
                        except (PermissionError, OSError):
                            continue
            except (PermissionError, OSError):
                continue
            if seen >= max_files_seen:
                break

    best.sort(key=lambda x: x[0], reverse=True)
    out = []
    for size, path in best[:limit]:
        out.append({
            "path": path,
            "size_mb": round(size / (1024 ** 2), 1),
            "size_human": _fmt_bytes(size),
        })
    return out


def run(parameters=None, **_ctx) -> str:
    params = dict(parameters or {})
    mode = str(params.get("mode") or params.get("action") or "ram").strip().lower()
    try:
        limit = int(params.get("limit") or 10)
    except (TypeError, ValueError):
        limit = 10
    limit = max(3, min(25, limit))
    try:
        min_mb = float(params.get("min_mb") or 80)
    except (TypeError, ValueError):
        min_mb = 80.0

    if mode in ("disk", "files", "arquivos", "disco", "storage"):
        modes = ["disk"]
    elif mode in ("both", "all", "tudo"):
        modes = ["ram", "disk"]
    else:
        modes = ["ram"]

    facts: dict[str, Any] = {"mode": "+".join(modes)}

    if "ram" in modes:
        if not _HAS:
            return failed(_ACTION, "psutil is not installed")
        mem = psutil.virtual_memory()
        top = _top_ram_processes(limit)
        facts["ram_total_gb"] = round(mem.total / (1024 ** 3), 2)
        facts["ram_used_gb"] = round(mem.used / (1024 ** 3), 2)
        facts["ram_percent"] = round(mem.percent, 1)
        facts["ram_available_gb"] = round(mem.available / (1024 ** 3), 2)
        if top:
            facts["top_ram_processes"] = "; ".join(
                f"{p['name']} pid={p['pid']} {_fmt_mb(p['rss_mb'])} ({p['mem_pct']}%)"
                for p in top
            )
            facts["top1_name"] = top[0]["name"]
            facts["top1_mb"] = top[0]["rss_mb"]
        else:
            facts["top_ram_processes"] = "none"

    if "disk" in modes:
        roots = _default_scan_roots()
        path_arg = str(params.get("path") or params.get("folder") or "").strip()
        if path_arg:
            p = Path(path_arg).expanduser()
            if p.is_dir():
                roots = [p] + roots
        files = _top_files(roots, limit=limit, min_mb=min_mb)
        facts["scan_roots"] = " | ".join(str(r) for r in roots[:6])
        if files:
            facts["top_files"] = "; ".join(
                f"{f['size_human']} → {f['path']}" for f in files
            )
            facts["top_file"] = files[0]["path"]
            facts["top_file_size"] = files[0]["size_human"]
        else:
            facts["top_files"] = f"none above {min_mb:.0f}MB in scanned folders"

    return done(_ACTION, **facts)


def top_memoria(parameters=None, **ctx) -> str:
    return run(parameters, **ctx)
