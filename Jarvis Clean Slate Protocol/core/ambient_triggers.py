from __future__ import annotations

import json
import queue
import threading
import time
import unicodedata
from pathlib import Path


def _load_clap_cfg():
    """Lê limiar de palmas em config/api_keys.json (sem quebrar se ausente)."""
    defaults = {
        "clap_peak": 0.14,
        "clap_min_gap": 0.12,
        "clap_max_gap": 1.0,
        "clap_cooldown": 2.0,
        "clap_reject_voice": True,
    }
    try:
        root = Path(__file__).resolve().parent.parent
        path = root / "config" / "api_keys.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return defaults
        out = dict(defaults)
        for k in list(defaults):
            if k in data and data[k] is not None:
                try:
                    if k == "clap_reject_voice":
                        out[k] = bool(data[k])
                    else:
                        out[k] = float(data[k])
                except (TypeError, ValueError):
                    pass
        # limites seguros
        out["clap_peak"] = min(0.9, max(0.04, out["clap_peak"]))
        out["clap_min_gap"] = min(0.5, max(0.05, out["clap_min_gap"]))
        out["clap_max_gap"] = min(2.5, max(0.3, out["clap_max_gap"]))
        out["clap_cooldown"] = min(10.0, max(0.5, out["clap_cooldown"]))
        return out
    except Exception:
        return defaults


class AmbientTriggers:
    """Detecta frase de ativacao e duas palmas enquanto o Jarvis aguarda."""

    FRASES_ATIVACAO = {
        "ola jarvis", "ola jarvi", "acorda jarvis", "acorda jarvi",
        "vamos acordar", "vamos acorda", "acordar jarvis", "hey jarvis",
    }
    FRASES_PARCIAIS = (
        "vamos acordar", "acorda jarvis", "ola jarvis", "hey jarvis", "acordar jarvis",
    )

    def __init__(self, callback, model_path="", logger=print, armed=None):
        self.callback = callback
        self.logger = logger if callable(logger) else print
        self.armed = armed or (lambda: True)
        self.model_path = Path(model_path) if model_path else None
        self.queue = queue.Queue(maxsize=64)
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.last_fire = 0.0
        self.last_clap = 0.0
        self.thread = None
        self._chunks_seen = 0
        self._last_heartbeat = 0.0
        self._peak_window = 0.0
        self.reload_settings()

    def reload_settings(self):
        cfg = _load_clap_cfg()
        self.clap_peak = cfg["clap_peak"]
        self.clap_min_gap = cfg["clap_min_gap"]
        self.clap_max_gap = cfg["clap_max_gap"]
        self.cooldown = cfg["clap_cooldown"]
        self.reject_voice = cfg["clap_reject_voice"]
        try:
            self.logger(
                f"[Ativacao] Limiar palmas={self.clap_peak:.3f} "
                f"gap={self.clap_min_gap:.2f}-{self.clap_max_gap:.2f}s "
                f"anti-voz={'on' if self.reject_voice else 'off'}"
            )
        except Exception:
            pass

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, daemon=True, name="jarvis-ativacao")
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        try:
            self.queue.put_nowait(None)
        except queue.Full:
            pass

    def feed(self, samples):
        if self.stop_event.is_set():
            return
        try:
            if not self.armed():
                return
        except Exception:
            return

        try:
            import numpy as np

            raw = np.asarray(samples)
            if raw.ndim > 1:
                mono = raw[:, 0]
            else:
                mono = raw
            if mono.dtype == np.int16:
                absolute = np.abs(mono.astype(np.float32)) / 32768.0
            else:
                absolute = np.abs(mono.astype(np.float32))
                if absolute.size and float(np.max(absolute)) > 1.5:
                    absolute = absolute / 32768.0
            if not absolute.size:
                return

            peak = float(np.max(absolute))
            rms = float(np.sqrt(np.mean(absolute * absolute))) + 1e-9
            crest = peak / rms

            self._chunks_seen += 1
            if peak > self._peak_window:
                self._peak_window = peak

            now = time.monotonic()
            if now - self._last_heartbeat >= 5.0:
                self._last_heartbeat = now
                try:
                    self.logger(
                        f"[Ativacao] Escutando… blocos={self._chunks_seen} "
                        f"peak_max={self._peak_window:.3f} (palma ~> {self.clap_peak:.2f})"
                    )
                except Exception:
                    pass
                self._peak_window = 0.0

            # Palma = pico alto + curto (crest alto). Voz contínua tem crest menor.
            is_clap = peak >= self.clap_peak
            if is_clap and self.reject_voice:
                # rejeita se parece fala sustentada (rms alto relativo + crest baixo)
                if crest < 2.0 and rms > self.clap_peak * 0.45:
                    is_clap = False
                # rejeita blocos longos "cheios" (fala)
                hot = float(np.mean(absolute > max(0.08, peak * 0.4)))
                if hot > 0.55:
                    is_clap = False

            fire = False
            with self.lock:
                if is_clap:
                    gap = now - self.last_clap
                    if self.last_clap > 0.0 and self.clap_min_gap <= gap <= self.clap_max_gap:
                        if now - self.last_fire >= self.cooldown:
                            self.last_fire = now
                            self.last_clap = 0.0
                            fire = True
                    else:
                        if gap > self.clap_max_gap or self.last_clap == 0.0:
                            self.last_clap = now
                elif self.last_clap and (now - self.last_clap) > self.clap_max_gap:
                    self.last_clap = 0.0

            if fire:
                try:
                    self.logger(f"[Ativacao] 2 PALMAS (peak={peak:.3f} crest={crest:.1f})")
                except Exception:
                    pass
                self._fire("duas palmas")

            try:
                pcm = np.asarray(samples)
                if pcm.dtype != np.int16:
                    if pcm.dtype in (np.float32, np.float64) and float(np.max(np.abs(pcm))) <= 1.5:
                        pcm = (np.clip(pcm, -1, 1) * 32767.0).astype(np.int16)
                    else:
                        pcm = pcm.astype(np.int16)
                self.queue.put_nowait(np.ascontiguousarray(pcm).reshape(-1).tobytes())
            except queue.Full:
                try:
                    self.queue.get_nowait()
                except Exception:
                    pass
            except Exception:
                pass
        except Exception as exc:
            try:
                self.logger(f"[Ativacao] feed erro: {exc}")
            except Exception:
                pass

    def _fire(self, reason):
        try:
            self.callback(reason)
        except Exception as exc:
            try:
                self.logger(f"[Ativacao] Falha ao ativar: {exc}")
            except Exception:
                pass

    @staticmethod
    def _normalizar(texto):
        sem_acentos = "".join(
            char for char in unicodedata.normalize("NFKD", texto.casefold())
            if not unicodedata.combining(char)
        )
        return " ".join("".join(c if c.isalnum() else " " for c in sem_acentos).split())

    def _frase_bate(self, phrase: str) -> bool:
        if not phrase:
            return False
        if phrase in self.FRASES_ATIVACAO:
            return True
        for trecho in self.FRASES_PARCIAIS:
            if trecho in phrase:
                return True
        tokens = phrase.split()
        if "jarvis" in tokens or "jarvi" in tokens:
            for w in ("acorda", "acordar", "ola", "vamos", "hey", "oi"):
                if w in tokens:
                    return True
        return False

    def _run(self):
        recognizer = None
        try:
            from vosk import Model, KaldiRecognizer, SetLogLevel
            SetLogLevel(-1)
            if self.model_path and self.model_path.is_dir():
                recognizer = KaldiRecognizer(Model(str(self.model_path)), 16000)
                self.logger("[Ativacao] Reconhecimento em portugues pronto.")
            else:
                self.logger(
                    "[Ativacao] Sem Vosk — 2 palmas ou Ctrl+Shift+J. "
                    "Voz: wake_vosk_model em config/api_keys.json"
                )
        except Exception as exc:
            self.logger(f"[Ativacao] Vosk indisponivel: {exc}")

        while not self.stop_event.is_set():
            try:
                chunk = self.queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if chunk is None:
                break
            try:
                if not self.armed():
                    continue
                if recognizer is None:
                    continue
                if recognizer.AcceptWaveform(chunk):
                    text = json.loads(recognizer.Result()).get("text", "")
                    phrase = self._normalizar(str(text))
                    if phrase:
                        try:
                            self.logger(f"[Ativacao] Ouvi: {phrase!r}")
                        except Exception:
                            pass
                    if self._frase_bate(phrase):
                        now = time.monotonic()
                        with self.lock:
                            if now - self.last_fire < self.cooldown:
                                continue
                            self.last_fire = now
                        self.logger(f"[Ativacao] Frase: {phrase!r}")
                        self._fire("voz")
            except Exception as exc:
                try:
                    self.logger(f"[Ativacao] Erro: {exc}")
                except Exception:
                    pass
