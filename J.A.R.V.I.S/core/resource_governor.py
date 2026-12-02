"""VRAM/process governor — unload Ollama when heavy apps use the GPU."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "config" / "resource_governor.json"
_stop = threading.Event()
_thread: threading.Thread | None = None
_unloaded = False


def _load_cfg() -> dict[str, Any]:
    defaults = {
        "vram_threshold_pct": 80,
        "poll_sec": 5,
        "heavy_processes": [
            "obs64.exe", "obs32.exe", "RobloxPlayerBeta.exe", "RobloxStudioBeta.exe",
            "FortniteClient-Win64-Shipping.exe", "Minecraft.Windows.exe",
            "javaw.exe", "code.exe", "devenv.exe",
        ],
        "model": os.getenv("LLM_MODEL") or "jarvis-os-coder",
    }
    try:
        if CFG.is_file():
            data = json.loads(CFG.read_text(encoding="utf-8"))
            defaults.update(data)
    except Exception:
        pass
    return defaults


def _heavy_running(names: list[str]) -> str | None:
    try:
        import psutil
        want = {n.lower() for n in names}
        for p in psutil.process_iter(["name"]):
            n = (p.info.get("name") or "").lower()
            if n in want:
                return n
    except Exception:
        pass
    return None


def _vram_pct() -> float | None:
    try:
        import subprocess
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None
        used, total = [float(x.strip()) for x in r.stdout.strip().split("\n")[0].split(",")]
        if total <= 0:
            return None
        return 100.0 * used / total
    except Exception:
        return None


def unload_ollama(model: str) -> bool:
    """Force model off VRAM via keep_alive 0."""
    import urllib.request
    body = json.dumps({"model": model, "keep_alive": 0, "prompt": ""}).encode()
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        urllib.request.urlopen(req, timeout=30).read()
        return True
    except Exception:
        try:
            import subprocess
            subprocess.run(["ollama", "stop", model], timeout=30, check=False,
                           capture_output=True)
            return True
        except Exception:
            return False


def reload_ollama_warmup() -> None:
    ps1 = ROOT / "scripts" / "jarvis_ollama_warmup.ps1"
    if ps1.is_file() and os.name == "nt":
        import subprocess
        subprocess.Popen(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
            creationflags=0x08000000 if os.name == "nt" else 0,
        )


def _set_cloud_route(enabled: bool) -> None:
    try:
        from core import network_fallback
        if hasattr(network_fallback, "set_force_cloud"):
            network_fallback.set_force_cloud(enabled)
        elif hasattr(network_fallback, "set_mode"):
            network_fallback.set_mode("cloud" if enabled else "local")
    except Exception:
        os.environ["JARVIS_FORCE_CLOUD"] = "1" if enabled else "0"


def _loop() -> None:
    global _unloaded
    cfg = _load_cfg()
    while not _stop.is_set():
        cfg = _load_cfg()
        heavy = _heavy_running(list(cfg.get("heavy_processes") or []))
        vram = _vram_pct()
        thr = float(cfg.get("vram_threshold_pct") or 80)
        need_unload = bool(heavy) or (vram is not None and vram >= thr)
        model = str(cfg.get("model") or "jarvis-os-coder")
        if need_unload and not _unloaded:
            unload_ollama(model)
            _set_cloud_route(True)
            _unloaded = True
        elif not need_unload and _unloaded:
            _set_cloud_route(False)
            reload_ollama_warmup()
            _unloaded = False
        _stop.wait(float(cfg.get("poll_sec") or 5))


def start_background() -> bool:
    global _thread
    if _thread and _thread.is_alive():
        return True
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="resource-governor", daemon=True)
    _thread.start()
    return True


def stop_background() -> None:
    _stop.set()
