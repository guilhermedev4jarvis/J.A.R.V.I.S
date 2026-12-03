"""Captura periódica da tela (intervalo configurável pelo usuário)."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path


def _cfg():
    defaults = {"screen_watch_interval_sec": 0, "screen_watch_dir": "Documents/Jarvis/screen_watch"}
    try:
        root = Path(__file__).resolve().parent.parent
        data = json.loads((root / "config" / "api_keys.json").read_text(encoding="utf-8"))
        if isinstance(data, dict):
            defaults["screen_watch_interval_sec"] = int(data.get("screen_watch_interval_sec") or 0)
            if data.get("screen_watch_dir"):
                defaults["screen_watch_dir"] = str(data["screen_watch_dir"])
    except Exception:
        pass
    return defaults


class ScreenWatch:
    """Salva screenshots a cada N segundos se screen_watch_interval_sec > 0."""

    def __init__(self, logger=print):
        self.logger = logger
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True, name="jarvis-screen-watch")
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.is_set():
            cfg = _cfg()
            interval = int(cfg.get("screen_watch_interval_sec") or 0)
            if interval <= 0:
                self._stop.wait(10)
                continue
            interval = max(5, min(interval, 3600))  # 5s .. 1h
            try:
                self._snap(cfg)
            except Exception as e:
                try:
                    self.logger(f"[ScreenWatch] {e}")
                except Exception:
                    pass
            self._stop.wait(interval)

    def _snap(self, cfg):
        try:
            import mss
            from datetime import datetime
            out = Path(cfg["screen_watch_dir"]).expanduser()
            if not out.is_absolute():
                out = Path.home() / out
            out.mkdir(parents=True, exist_ok=True)
            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            path = out / f"watch_{ts}.png"
            with mss.mss() as sct:
                sct.shot(output=str(path))
            self.logger(f"[ScreenWatch] {path.name}")
        except ImportError:
            # fallback pyautogui / PIL
            try:
                import pyautogui
                from datetime import datetime
                out = Path(cfg["screen_watch_dir"]).expanduser()
                if not out.is_absolute():
                    out = Path.home() / out
                out.mkdir(parents=True, exist_ok=True)
                ts = datetime.now().strftime("%Y%m%d_%H%M%S")
                path = out / f"watch_{ts}.png"
                pyautogui.screenshot(str(path))
                self.logger(f"[ScreenWatch] {path.name}")
            except Exception as e:
                raise e
