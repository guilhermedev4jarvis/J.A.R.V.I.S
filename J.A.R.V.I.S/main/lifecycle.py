"""Process lifecycle: loading animation → main UI."""
from __future__ import annotations

import atexit
import logging
import os
import signal
import sys
from typing import Any

from main.state import SHUTDOWN_EVENT

_log = logging.getLogger("jarvis.lifecycle")


def _register_shutdown_hooks() -> None:
    def _flag(*_a: Any) -> None:
        SHUTDOWN_EVENT.set()
        print("\n[JARVIS] shutdown signal", flush=True)

    try:
        signal.signal(signal.SIGINT, _flag)
    except Exception:
        pass
    try:
        signal.signal(signal.SIGTERM, _flag)
    except Exception:
        pass

    def _atexit() -> None:
        SHUTDOWN_EVENT.set()
        try:
            from memory.memory_manager import update_memory
            update_memory({})
        except Exception:
            pass

    atexit.register(_atexit)


def _run_loading_animation() -> int:
    """Fullscreen cinematic loading (images + rings). Returns 0 ok, 2 abort."""
    if (os.getenv("JARVIS_SKIP_LOADING") or "").strip().lower() in ("1", "true", "yes"):
        return 0
    os.environ["JARVIS_FORCE_PREBOOT"] = "1"
    os.environ.pop("JARVIS_SKIP_PREBOOT_UI", None)
    # Don't let preboot spawn a second main process
    os.environ["JARVIS_LOADING_ONLY"] = "1"
    try:
        from main.preboot_loading_screen import run_gui
        return int(run_gui(overall_timeout=float(os.getenv("JARVIS_LOADING_TIMEOUT", "45"))))
    except Exception as e:
        print(f"[JARVIS] loading animation skip: {e}", flush=True)
        return 0


def main() -> None:
    """py -m main → abilities scan → loading animation → UI + actions."""
    import importlib
    import atexit

    def _purge_abilities():
        try:
            from core.self_inspector import destroy_abilities
            destroy_abilities()
        except Exception:
            pass

    atexit.register(_purge_abilities)
    try:
        from core.self_inspector import scan_and_write
        scan_and_write()
    except Exception as e:
        print(f"[JARVIS] self_inspector: {e}", flush=True)

    _register_shutdown_hooks()
    code = _run_loading_animation()
    if code == 2:
        print("[JARVIS] Loading cancelado.", flush=True)
        sys.exit(0)
    os.environ["JARVIS_SKIP_PREBOOT"] = "1"
    os.environ.pop("JARVIS_LOADING_ONLY", None)
    _app = importlib.import_module("main.app")
    return _app.main()


__all__ = ["main", "_register_shutdown_hooks"]
