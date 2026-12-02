"""High-speed disk X-ray: scandir + ThreadPoolExecutor, safe on NTFS junctions."""
from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

# Critical / never auto-delete
_CRITICAL_PREFIXES = (
    "windows", "program files", "program files (x86)", "programdata",
    "system volume information", "$recycle.bin", "jarvis_memory", "ollama",
)
_SAFE_CACHE_HINTS = (
    "temp", "tmp", "cache", "caches", "temporary internet files",
    "iNetCache".lower(), "code cache", "gpu cache", "shadercache",
)
_BROWSER_CACHE_PARTS = ("google\\chrome", "microsoft\\edge", "mozilla\\firefox", "opera software")


@dataclass
class DirStat:
    path: str
    size: int = 0
    files: int = 0
    protected_hits: int = 0


def _is_critical(path: str) -> bool:
    low = path.replace("/", "\\").lower()
    parts = [p for p in low.split("\\") if p]
    for p in parts:
        if p in _CRITICAL_PREFIXES or p.startswith("jarvis"):
            return True
    if "jarvis_memory" in low:
        return True
    return False


def _dir_size(path: str, max_depth: int = 12, depth: int = 0) -> DirStat:
    st = DirStat(path=path)
    if depth > max_depth:
        return st
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_file(follow_symlinks=False):
                        try:
                            st.size += entry.stat(follow_symlinks=False).st_size
                            st.files += 1
                        except OSError:
                            st.protected_hits += 1
                    elif entry.is_dir(follow_symlinks=False):
                        sub = _dir_size(entry.path, max_depth=max_depth, depth=depth + 1)
                        st.size += sub.size
                        st.files += sub.files
                        st.protected_hits += sub.protected_hits
                except (PermissionError, OSError):
                    st.protected_hits += 1
    except (PermissionError, OSError, FileNotFoundError):
        st.protected_hits += 1
    return st


def _top_level_dirs(root: str) -> list[str]:
    out = []
    try:
        with os.scandir(root) as it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        out.append(entry.path)
                except (PermissionError, OSError):
                    continue
    except (PermissionError, OSError, FileNotFoundError):
        pass
    return out


def _scan_files_top(root: str, limit_walk: int = 8000) -> list[tuple[str, int, float]]:
    """Collect individual files with size and mtime; bounded for speed."""
    files: list[tuple[str, int, float]] = []
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, followlinks=False):
        # prune critical deep system trees partially
        base = Path(dirpath).name.lower()
        if base in ("system volume information", "$recycle.bin", "windows\\csc"):
            dirnames.clear()
            continue
        # don't descend into reparse-heavy junk
        dirnames[:] = [d for d in dirnames if d.lower() not in ("system volume information", "$recycle.bin")]
        for name in filenames:
            fp = os.path.join(dirpath, name)
            try:
                st = os.stat(fp, follow_symlinks=False)
                if os.path.islink(fp):
                    continue
                files.append((fp, st.st_size, st.st_mtime))
                count += 1
            except OSError:
                continue
        if count >= limit_walk:
            break
    files.sort(key=lambda x: x[1], reverse=True)
    return files


def _volume_summary(path: str) -> dict[str, Any]:
    try:
        import psutil
        usage = psutil.disk_usage(path)
        fstype = ""
        for p in psutil.disk_partitions(all=False):
            if os.path.normcase(p.mountpoint.rstrip("\\/")) == os.path.normcase(path.rstrip("\\/")):
                fstype = p.fstype
                break
            # Windows drive letter match
            if path[:2].upper() == p.mountpoint[:2].upper():
                fstype = p.fstype
                break
        return {
            "path": path,
            "total_gb": round(usage.total / (1024**3), 2),
            "used_gb": round(usage.used / (1024**3), 2),
            "free_gb": round(usage.free / (1024**3), 2),
            "percent": usage.percent,
            "filesystem": fstype or "unknown",
        }
    except Exception as e:
        return {"path": path, "error": type(e).__name__}


def _bytes_gb(n: int) -> float:
    return round(n / (1024**3), 3)


def _bytes_mb(n: int) -> float:
    return round(n / (1024**2), 1)


def detect_safe_cleanup_targets(root: str) -> dict[str, Any]:
    """Estimate space in temp/cache/recycle/old downloads — never under Jarvis_Memory."""
    targets: list[dict[str, Any]] = []
    total = 0
    candidates: list[str] = []
    home = os.path.expanduser("~")
    env_temp = os.environ.get("TEMP") or os.environ.get("TMP")
    if env_temp:
        candidates.append(env_temp)
    candidates.extend([
        r"C:\Windows\Temp",
        os.path.join(home, "AppData", "Local", "Temp"),
        os.path.join(home, "Downloads"),
    ])
    # browser caches (best-effort)
    local = os.path.join(home, "AppData", "Local")
    for rel in (
        r"Google\Chrome\User Data\Default\Cache",
        r"Microsoft\Edge\User Data\Default\Cache",
        r"Opera Software\Opera GX Stable\Cache",
    ):
        candidates.append(os.path.join(local, rel))

    cutoff = time.time() - 60 * 86400
    for c in candidates:
        if not c or not os.path.isdir(c):
            continue
        if _is_critical(c) and "temp" not in c.lower() and "cache" not in c.lower() and "downloads" not in c.lower():
            continue
        if "jarvis_memory" in c.lower():
            continue
        st = _dir_size(c, max_depth=8)
        if st.size <= 0:
            continue
        kind = "temp"
        if "download" in c.lower():
            kind = "downloads_old_est"
            # only count files older than 60 days approximately via walk sample
            old_size = 0
            try:
                for dirpath, _, filenames in os.walk(c):
                    for name in filenames:
                        fp = os.path.join(dirpath, name)
                        try:
                            s = os.stat(fp)
                            if s.st_mtime < cutoff:
                                old_size += s.st_size
                        except OSError:
                            pass
                    break  # top-level only for speed; full scan already in dir_size
            except OSError:
                old_size = st.size // 2
            st.size = old_size
            if st.size <= 0:
                continue
        elif "cache" in c.lower():
            kind = "browser_or_app_cache"
        targets.append({
            "path": c,
            "kind": kind,
            "size_gb": _bytes_gb(st.size),
            "size_mb": _bytes_mb(st.size),
            "safe": True,
        })
        total += st.size
    return {
        "targets": sorted(targets, key=lambda x: x["size_gb"], reverse=True),
        "reclaimable_gb": _bytes_gb(total),
        "note": "Limpeza só de caches/temps seguros; J:\\Jarvis_Memory e pastas críticas bloqueadas.",
    }


def analyze_path(path: str, *, max_workers: int = 6, top_dirs: int = 20, top_files: int = 15) -> dict[str, Any]:
    path = os.path.abspath(path)
    t0 = time.perf_counter()
    volume = _volume_summary(path if os.path.ismount(path) or (len(path) == 3 and path[1] == ":") else os.path.splitdrive(path)[0] + os.sep)
    if not volume.get("filesystem") and len(path) >= 2 and path[1] == ":":
        volume = _volume_summary(path[:2] + "\\")

    top_dirs_list = _top_level_dirs(path)
    dir_stats: list[DirStat] = []
    workers = min(max_workers, max(1, len(top_dirs_list)))
    if top_dirs_list:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(_dir_size, d, 10): d for d in top_dirs_list}
            for fut in as_completed(futs):
                try:
                    dir_stats.append(fut.result())
                except Exception:
                    continue
    else:
        dir_stats.append(_dir_size(path, max_depth=10))

    dir_stats.sort(key=lambda d: d.size, reverse=True)
    total_for_pct = volume.get("used_gb", 0) * (1024**3) or sum(d.size for d in dir_stats) or 1
    ranking_dirs = []
    for d in dir_stats[:top_dirs]:
        ranking_dirs.append({
            "path": d.path,
            "size_gb": _bytes_gb(d.size),
            "size_mb": _bytes_mb(d.size),
            "files": d.files,
            "percent_of_used": round(100.0 * d.size / total_for_pct, 2),
            "protected_hits": d.protected_hits,
            "critical": _is_critical(d.path),
        })

    big_files = _scan_files_top(path, limit_walk=12000)[:top_files]
    ranking_files = []
    for fp, sz, mt in big_files:
        ranking_files.append({
            "path": fp,
            "size_gb": _bytes_gb(sz),
            "size_mb": _bytes_mb(sz),
            "mtime": datetime.fromtimestamp(mt).isoformat(timespec="seconds"),
        })

    cleanup = detect_safe_cleanup_targets(path)
    elapsed = round(time.perf_counter() - t0, 3)
    return {
        "root": path,
        "volume": volume,
        "top_directories": ranking_dirs,
        "top_files": ranking_files,
        "safe_cleanup": cleanup,
        "elapsed_sec": elapsed,
        "scanned_top_dirs": len(top_dirs_list) or 1,
    }


def analyze_all_mounted(*, max_workers: int = 4) -> dict[str, Any]:
    roots: list[str] = []
    try:
        import psutil
        for p in psutil.disk_partitions(all=False):
            if p.fstype and p.mountpoint:
                roots.append(p.mountpoint)
    except Exception:
        roots = [os.path.abspath(os.sep)]
    reports = []
    for r in roots:
        try:
            reports.append(analyze_path(r, max_workers=max_workers))
        except Exception as e:
            reports.append({"root": r, "error": type(e).__name__})
    return {"volumes": reports, "count": len(reports)}


def safe_clean_temps(targets: Iterable[str] | None = None) -> dict[str, Any]:
    """Delete only files under known safe temp/cache paths. Never Jarvis_Memory."""
    import shutil
    cleaned = []
    errors = []
    freed = 0
    plan = detect_safe_cleanup_targets(os.path.expanduser("~"))
    allowed = {t["path"] for t in plan["targets"] if t.get("safe")}
    for path in targets or list(allowed):
        if path not in allowed and not any(path.startswith(a) for a in allowed):
            errors.append({"path": path, "error": "not_in_safe_list"})
            continue
        if _is_critical(path) and "temp" not in path.lower() and "cache" not in path.lower():
            errors.append({"path": path, "error": "critical_blocked"})
            continue
        if "jarvis_memory" in path.lower():
            errors.append({"path": path, "error": "jarvis_memory_blocked"})
            continue
        try:
            before = _dir_size(path, max_depth=6).size
            # only clear contents of temp/cache, not entire Downloads tree blindly
            if "download" in path.lower():
                errors.append({"path": path, "error": "downloads_require_explicit_file_list"})
                continue
            with os.scandir(path) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_file(follow_symlinks=False):
                            os.unlink(entry.path)
                        elif entry.is_dir(follow_symlinks=False):
                            shutil.rmtree(entry.path, ignore_errors=True)
                    except OSError:
                        continue
            after = _dir_size(path, max_depth=4).size
            freed += max(0, before - after)
            cleaned.append(path)
        except OSError as e:
            errors.append({"path": path, "error": str(e)})
    return {
        "cleaned": cleaned,
        "errors": errors,
        "freed_gb": _bytes_gb(freed),
    }
