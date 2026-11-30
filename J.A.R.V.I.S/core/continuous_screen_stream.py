"""Continuous screen region streamer (OBS-style) with 30-frame circular replay buffer."""
from __future__ import annotations

import asyncio
from collections import deque
import io
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Optional

_log = logging.getLogger("jarvis.screen_stream")
CONFIG_PATH = Path("config/screen_stream.json")


class ContinuousScreenStream:
    def __init__(self, buffer_size: int = 30) -> None:
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._live_session: Any = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._first_frame_logged = False
        self.latest_frame_bytes: Optional[bytes] = None
        self.frame_buffer: deque[tuple[float, bytes]] = deque(maxlen=buffer_size)
        self._buffer_lock = threading.Lock()
        self.config = self._load_config()

    def _load_config(self) -> dict[str, Any]:
        default = {
            "enabled": True,
            "fps": 1.0,
            "quality": 65,
            "max_width": 1280,
            "region": None,
        }
        if CONFIG_PATH.exists():
            try:
                raw_txt = CONFIG_PATH.read_text(encoding="utf-8").strip()
                if raw_txt:
                    data = json.loads(raw_txt)
                    if isinstance(data, dict):
                        default.update(data)
                        return default
            except Exception as e:
                print(f"[JARVIS] Recriando config/screen_stream.json inválido: {e}", flush=True)
        try:
            CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_PATH.write_text(json.dumps(default, indent=2), encoding="utf-8")
        except Exception:
            pass
        return default

    def save_config(self, **kwargs: Any) -> dict[str, Any]:
        self.config.update(kwargs)
        CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(self.config, indent=2), encoding="utf-8")
        return self.config

    def bind_live_session(self, session: Any, loop: Optional[asyncio.AbstractEventLoop] = None) -> None:
        self._live_session = session
        self._first_frame_logged = False
        try:
            self._loop = loop or asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None
        print("[JARVIS] ScreenStream vinculado à sessão Gemini Live.", flush=True)

    def unbind_live_session(self) -> None:
        self._live_session = None
        self._loop = None

    def start(self) -> bool:
        if self._running:
            return True
        if not self.config.get("enabled", True):
            return False

        try:
            import mss  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            print("[JARVIS] ScreenStream skip: instale 'mss' e 'pillow'.", flush=True)
            return False

        self._running = True
        self._thread = threading.Thread(
            target=self._capture_loop,
            name="JarvisScreenStream",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        self._running = False

    def get_past_frames(self, seconds_ago: float = 10.0, count: int = 3) -> list[tuple[float, bytes]]:
        with self._buffer_lock:
            items = list(self.frame_buffer)
        if not items:
            return []

        now = time.time()
        target_ts = now - max(0.0, float(seconds_ago))
        closest = sorted(items, key=lambda x: abs(x[0] - target_ts))[:max(1, min(5, count))]
        return sorted(closest, key=lambda x: x[0])

    def inject_past_frames_to_live(self, seconds_ago: float = 10.0, count: int = 3) -> tuple[bool, str]:
        frames = self.get_past_frames(seconds_ago=seconds_ago, count=count)
        if not frames:
            return False, "Buffer de vídeo ainda está vazio."
        if not (self._live_session and self._loop and not self._loop.is_closed()):
            return False, "Sessão Gemini Live indisponível para injeção."

        now = time.time()

        async def _inject():
            import base64
            parts = []
            for ts, f_bytes in frames:
                age = now - ts
                b64 = base64.b64encode(f_bytes).decode("ascii")
                parts.append({"inline_data": {"mime_type": "image/jpeg", "data": b64}})
                parts.append({"text": f"[REPLAY BUFFER: captura de {age:.1f} segundos atrás]"})

            parts.append({
                "text": (
                    "Analise essas capturas passadas da tela que acabaram de ser recuperadas "
                    "do buffer de 30 segundos e responda à pergunta do usuário sobre o que estava na tela."
                )
            })
            await self._live_session.send_client_content(
                turns={"role": "user", "parts": parts},
                turn_complete=True,
            )

        asyncio.run_coroutine_threadsafe(_inject(), self._loop)
        ages = ", ".join(f"{now - ts:.1f}s" for ts, _ in frames)
        return True, f"Injetados {len(frames)} frame(s) de [{ages}] atrás."

    async def _send_frame_coro(self, session: Any, frame_bytes: bytes) -> None:
        try:
            from google.genai import types
            blob = types.Blob(data=frame_bytes, mime_type="image/jpeg")
            try:
                await session.send_realtime_input(video=blob)
            except TypeError:
                await session.send_realtime_input(media=blob)

            if not self._first_frame_logged:
                self._first_frame_logged = True
                print("[JARVIS] ScreenStream: primeiro frame enviado com sucesso ao Gemini Live!", flush=True)
        except Exception as e:
            if not self._first_frame_logged:
                self._first_frame_logged = True
                print(f"[JARVIS] ScreenStream ERRO ao enviar frame: {e}", flush=True)

    def _capture_loop(self) -> None:
        import mss
        from PIL import Image

        with mss.mss() as sct:
            while self._running:
                t0 = time.time()
                if self.config.get("enabled", True):
                    try:
                        region = self.config.get("region")
                        monitor = region if isinstance(region, dict) else sct.monitors[1]
                        raw = sct.grab(monitor)
                        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")

                        max_w = int(self.config.get("max_width", 1280))
                        if img.width > max_w > 0:
                            ratio = max_w / float(img.width)
                            img = img.resize((max_w, int(img.height * ratio)), Image.Resampling.LANCZOS)

                        buf = io.BytesIO()
                        img.save(buf, format="JPEG", quality=int(self.config.get("quality", 65)))
                        frame_bytes = buf.getvalue()
                        self.latest_frame_bytes = frame_bytes

                        with self._buffer_lock:
                            self.frame_buffer.append((time.time(), frame_bytes))

                        if self._live_session and self._loop and not self._loop.is_closed():
                            asyncio.run_coroutine_threadsafe(
                                self._send_frame_coro(self._live_session, frame_bytes),
                                self._loop,
                            )
                    except Exception as e:
                        print(f"[JARVIS] ScreenStream erro de captura: {e}", flush=True)
                        time.sleep(2.0)

                fps = max(0.2, min(5.0, float(self.config.get("fps", 1.0))))
                elapsed = time.time() - t0
                time.sleep(max(0.05, (1.0 / fps) - elapsed))


screen_stream = ContinuousScreenStream(buffer_size=30)
