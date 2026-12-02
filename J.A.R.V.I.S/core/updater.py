"""JarvisOS local updater — version compare + zip apply (Windows-friendly)."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import Any
from urllib.request import urlopen, Request

ROOT = Path(__file__).resolve().parents[1]


def read_version() -> str:
    for p in (ROOT / "VERSION", ROOT / "config" / "update_channel.json"):
        if not p.is_file():
            continue
        if p.name == "VERSION":
            return p.read_text(encoding="utf-8").strip() or "0.0.0"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            return str(data.get("current_version") or "0.0.0")
        except Exception:
            continue
    return "0.0.0"


def _parse_ver(v: str) -> tuple[int, ...]:
    parts = []
    for x in (v or "0").strip().lstrip("v").split("."):
        try:
            parts.append(int("".join(ch for ch in x if ch.isdigit()) or "0"))
        except Exception:
            parts.append(0)
    return tuple(parts or (0,))


def is_newer(remote: str, local: str | None = None) -> bool:
    local = local or read_version()
    return _parse_ver(remote) > _parse_ver(local)


def load_channel() -> dict[str, Any]:
    p = ROOT / "config" / "update_channel.json"
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"current_version": read_version(), "manifest_url": ""}


def fetch_manifest(url: str | None = None) -> dict[str, Any] | None:
    url = (url or load_channel().get("manifest_url") or "").strip()
    if not url:
        return None
    req = Request(url, headers={"User-Agent": "JarvisOS-Updater/1.0"})
    with urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def check_for_updates() -> dict[str, Any]:
    local = read_version()
    ch = load_channel()
    out: dict[str, Any] = {
        "ok": True,
        "local_version": local,
        "update_available": False,
        "manifest": None,
    }
    try:
        man = fetch_manifest(ch.get("manifest_url"))
    except Exception as e:
        out["ok"] = False
        out["error"] = f"{type(e).__name__}: {e}"
        return out
    if not man:
        out["message"] = "Sem manifest_url configurada — use ATUALIZAR_LOCAL.bat com um ZIP."
        return out
    out["manifest"] = man
    remote = str(man.get("version") or man.get("current_version") or "")
    out["remote_version"] = remote
    out["update_available"] = is_newer(remote, local)
    out["zip_url"] = man.get("zip_url") or man.get("download_url")
    out["changelog"] = man.get("changelog") or man.get("notes") or ""
    return out


def apply_zip(zip_path: str | Path, *, backup: bool = True) -> dict[str, Any]:
    """Merge update zip into project root (skips .venv, memory user data optional)."""
    zip_path = Path(zip_path)
    if not zip_path.is_file():
        return {"ok": False, "error": "zip_not_found"}
    backup_dir = None
    if backup:
        backup_dir = ROOT / "backups" / f"pre_update_{read_version()}"
        backup_dir.mkdir(parents=True, exist_ok=True)
    skip_prefixes = (".venv/", ".venv\\", "memory/", "memory\\", "backups/", "backups\\")
    extracted = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        # detect single top folder J.A.R.V.I.S/
        prefix = ""
        if names and names[0].endswith("/") and names[0].count("/") == 1:
            # could be J.A.R.V.I.S/
            top = names[0]
            if all(n.startswith(top) or n == top for n in names if n):
                prefix = top
        for info in zf.infolist():
            name = info.filename
            if name.endswith("/"):
                continue
            rel = name[len(prefix):] if prefix and name.startswith(prefix) else name
            if not rel or rel.startswith(skip_prefixes) or any(rel.startswith(s) for s in skip_prefixes):
                continue
            # never overwrite user secrets
            if rel.replace("\\", "/") in (
                "config/api_keys.json",
                "config/secrets.vault",
                ".env",
            ):
                continue
            dest = ROOT / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if backup and dest.is_file() and backup_dir is not None:
                bdest = backup_dir / rel
                bdest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    shutil.copy2(dest, bdest)
                except Exception:
                    pass
            with zf.open(info) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
            extracted.append(rel)
    # refresh VERSION from zip if present
    return {
        "ok": True,
        "extracted": len(extracted),
        "backup": str(backup_dir) if backup_dir else None,
        "version": read_version(),
    }


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()
