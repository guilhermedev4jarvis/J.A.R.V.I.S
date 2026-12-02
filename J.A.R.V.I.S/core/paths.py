"""core/paths.py — External cold storage (J:\\Jarvis_Memory) + SSD-local hot paths."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any


def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


BASE_DIR = get_base_dir()

def project_install_root() -> Path:
    """Prefer J:\\J.A.R.V.I.S when installed there; else BASE_DIR."""
    if _IS_WIN:
        j = Path("J:/J.A.R.V.I.S")
        try:
            if j.is_dir() and (j / "main").is_dir():
                return j
        except OSError:
            pass
    return BASE_DIR


def get_appdata_root() -> Path:
    """Writable root for packaged installs (%APPDATA%\\JARVIS_OS on Windows)."""
    if _IS_WIN:
        base = os.getenv("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        p = Path(base) / "JARVIS_OS"
    else:
        p = Path.home() / ".local" / "share" / "jarvis_os"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def use_appdata_for_mutable() -> bool:
    return (os.getenv("JARVIS_USE_APPDATA") or "").strip().lower() in ("1", "true", "yes") or bool(
        getattr(sys, "frozen", False)
    )
_IS_WIN = sys.platform.startswith("win")

# Cold storage root (HD USB 2.0 ~35 MB/s) — models & archives only
_DEFAULT_EXTERNAL = Path("J:/Jarvis_Memory") if _IS_WIN else None
# Legacy + install fallback on internal SSD
_C_FALLBACK = Path("C:/JARVIS") if _IS_WIN else None


def _writable(p: Path | None) -> bool:
    if p is None:
        return False
    s = str(p)
    if not _IS_WIN and (s.startswith("C:") or s.startswith("J:") or s.startswith("C:/") or s.startswith("J:/")):
        return False
    try:
        p.mkdir(parents=True, exist_ok=True)
        probe = p / ".jarvis_write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def external_drive_root() -> Path | None:
    """Configurable cold storage: JARVIS_EXTERNAL_DRIVE (default J:\\Jarvis_Memory)."""
    raw = (os.getenv("JARVIS_EXTERNAL_DRIVE") or "").strip()
    if raw:
        return Path(raw)
    return _DEFAULT_EXTERNAL


def external_drive_available() -> bool:
    root = external_drive_root()
    if not _IS_WIN or root is None:
        return False
    try:
        drive = Path(str(root)[:3]) if len(str(root)) >= 3 else Path("J:/")
        if not drive.exists():
            # also accept root itself
            if not root.exists() and not Path("J:/").exists():
                return False
        return _writable(root)
    except OSError:
        return False


def datacenter_available() -> bool:
    """True if external HD is mounted and writable (models / backups)."""
    return external_drive_available()


def get_ssd_root() -> Path:
    """Fast local root for code + hot memory (never on USB 2.0 HD)."""
    raw = (os.getenv("JARVIS_SSD_DIR") or "").strip()
    if raw:
        p = Path(raw)
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    if use_appdata_for_mutable():
        return get_appdata_root()
    if _IS_WIN and _C_FALLBACK is not None and _writable(_C_FALLBACK):
        return _C_FALLBACK
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return BASE_DIR


def get_data_dir() -> Path:
    """
    General data dir for non-critical / mixed data.
    Prefer JARVIS_DATA_DIR; else external when available; else SSD.
    Hot paths (memory episodic / knowledge) use get_ssd_root() explicitly.
    """
    raw = (os.getenv("JARVIS_DATA_DIR") or "").strip()
    if raw:
        p = Path(raw)
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    if external_drive_available():
        # External root IS the data center (J:\Jarvis_Memory)
        p = external_drive_root()  # type: ignore[operator]
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    return get_ssd_root()


def data_path(*parts: str) -> Path:
    return get_data_dir().joinpath(*parts)


def memory_dir() -> Path:
    """ALWAYS on internal SSD — episodic DB + RAG latency critical."""
    d = get_ssd_root() / "memory"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def episodic_memory_db() -> Path:
    return memory_dir() / "episodic_memory.db"


def knowledge_docs_dir() -> Path:
    d = memory_dir() / "knowledge_docs"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def backups_dir() -> Path:
    """Archives on external HD when present; else SSD."""
    if external_drive_available():
        d = external_drive_root() / "backups"  # type: ignore[operator]
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return d
    d = get_ssd_root() / "backups"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def cache_dir() -> Path:
    d = get_ssd_root() / "cache"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def ollama_models_dir() -> Path:
    """
    Ollama model blobs on external HD (slow USB OK once — kept in VRAM with keep_alive -1).
    Default: J:\\Jarvis_Memory\\Ollama\\models
    """
    env = (os.getenv("OLLAMA_MODELS") or "").strip()
    if env:
        p = Path(env)
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    if external_drive_available():
        p = external_drive_root() / "Ollama" / "models"  # type: ignore[operator]
        try:
            p.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
        return p
    # SSD fallback
    p = get_ssd_root() / "Ollama" / "models"
    try:
        p.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return p


def get_house_map_dir() -> Path:
    d = memory_dir() / "house_map"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return d


def get_house_dimensions_file() -> Path:
    return memory_dir() / "house_dimensions.json"


def _j_filesystem() -> str | None:
    if not _IS_WIN:
        return None
    try:
        import psutil
        for p in psutil.disk_partitions(all=False):
            mp = (p.mountpoint or "").upper().rstrip("\\/")
            if mp in ("J:", "J"):
                return (p.fstype or "").upper() or None
    except Exception:
        pass
    return None


def validate_datacenter() -> dict[str, Any]:
    result: dict[str, Any] = {
        "j_connected": False,
        "writable": False,
        "filesystem": None,
        "ok_for_ollama": False,
        "warnings": [],
        "external_drive": str(external_drive_root() or ""),
        "data_dir": str(get_data_dir()),
        "ssd_root": str(get_ssd_root()),
        "ollama_models": str(ollama_models_dir()),
        "memory_dir": str(memory_dir()),
        "backups_dir": str(backups_dir()),
    }
    if not _IS_WIN:
        result["warnings"].append("Validação J: só se aplica no Windows.")
        return result
    j = Path("J:/")
    result["j_connected"] = j.exists()
    if not result["j_connected"]:
        result["warnings"].append("Unidade J: ausente — modelos/backups no SSD local.")
        return result
    result["writable"] = external_drive_available()
    fs = _j_filesystem()
    result["filesystem"] = fs
    if fs in ("NTFS", "EXFAT"):
        result["ok_for_ollama"] = result["writable"]
    elif fs == "FAT32":
        result["warnings"].append(
            "J: está em FAT32 — arquivos do qwen2.5-coder:7b ultrapassam 4 GB. Formate em NTFS."
        )
        result["ok_for_ollama"] = False
    elif fs:
        result["warnings"].append(f"Sistema de arquivos J: desconhecido: {fs}")
    return result


def ensure_data_layout() -> dict:
    ssd = get_ssd_root()
    created: list[str] = []
    # Hot paths always on SSD
    for sub in (
        "memory", "memory/biometrics", "memory/audit", "memory/knowledge_docs",
        "memory/house_map", "cache", "cache/whisper", "cache/piper", "logs",
    ):
        d = ssd / sub
        try:
            d.mkdir(parents=True, exist_ok=True)
            created.append(str(d))
        except OSError as e:
            created.append(f"{d}: {e}")
    # Cold paths
    ollama_models_dir()
    backups_dir()
    get_house_map_dir()
    dim = get_house_dimensions_file()
    if not dim.is_file():
        try:
            from core.house_map import ensure_default_dimensions
            ensure_default_dimensions()
        except Exception:
            pass
    return {
        "data_dir": str(get_data_dir()),
        "ssd_root": str(ssd),
        "base_dir": str(BASE_DIR),
        "external_drive": str(external_drive_root() or ""),
        "datacenter": datacenter_available(),
        "ollama_models": str(ollama_models_dir()),
        "memory_dir": str(memory_dir()),
        "backups_dir": str(backups_dir()),
        "house_map": str(get_house_map_dir()),
        "validation": validate_datacenter(),
        "paths": created,
    }
