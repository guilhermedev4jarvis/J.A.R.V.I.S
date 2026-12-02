"""Wake-word offline e comparação local 1:1 de locutor (opcional).

Instalação opcional: ``pip install -r requirements-voice.txt``.
Defina JARVIS_WAKEWORD_MODEL_PATH para o modelo openWakeWord local. O módulo
não baixa modelos silenciosamente nem ativa o microfone por conta própria.

ATENÇÃO: a impressão vocal simples deste módulo é anti-erro acidental, não
anti-spoofing. Não substitui senha/token, confirmação humana ou biometria forte.
"""
from __future__ import annotations

import json
import os
import time
import wave
import threading
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
PROFILE = ROOT / "memory" / "biometrics" / "wake_voice_profile.json"
SAMPLE_RATE = 16000
WAKE_THRESHOLD = float(os.getenv("JARVIS_WAKEWORD_THRESHOLD", "0.55"))
SPEAKER_THRESHOLD = float(os.getenv("JARVIS_SPEAKER_THRESHOLD", "0.90"))
_RECENT_LOCK = threading.RLock()
_RECENT_CHUNKS: deque[tuple[float, bytes]] = deque(maxlen=240)
_RECENT_WINDOW_SECONDS = 8.0


@dataclass
class SpeakerResult:
    accepted: bool
    score: float
    threshold: float
    detail: str


def _pcm_features(pcm16: bytes, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    if sample_rate != SAMPLE_RATE:
        raise ValueError("O perfil de locutor usa áudio PCM16 a 16000 Hz.")
    audio = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
    if audio.size < SAMPLE_RATE:
        raise ValueError("Grave pelo menos 1 segundo de voz limpa.")
    audio = audio - float(audio.mean())
    peak = float(np.max(np.abs(audio))) or 1.0
    audio = audio / peak
    frame, hop, nfft = 400, 160, 512
    window = np.hanning(frame).astype(np.float32)
    frames = []
    for start in range(0, max(1, len(audio) - frame + 1), hop):
        chunk = audio[start:start + frame]
        if len(chunk) < frame:
            break
        frames.append(np.abs(np.fft.rfft(chunk * window, n=nfft)))
    if len(frames) < 8:
        raise ValueError("Amostra curta demais para comparação de locutor.")
    spec = np.stack(frames)
    # Bandas em escala linear: assinatura acústica aproximada e leve.
    edges = np.linspace(0, spec.shape[1], 41).astype(int)
    band = np.stack([
        np.log1p(spec[:, lo:hi].mean(axis=1)) if hi > lo else np.zeros(spec.shape[0])
        for lo, hi in zip(edges[:-1], edges[1:])
    ], axis=1)
    mid = max(1, band.shape[0] // 2)
    vector = np.concatenate((band.mean(0), band.std(0), band[mid:].mean(0) - band[:mid].mean(0)))
    vector = vector.astype(np.float32)
    return vector / (np.linalg.norm(vector) + 1e-9)


def enroll_speaker(pcm16: bytes, *, label: str = "owner") -> dict:
    """Enroll from a clean, locally recorded 1–20 s PCM16 mono clip."""
    if not 1 <= len(pcm16) / (SAMPLE_RATE * 2) <= 20:
        raise ValueError("A amostra de cadastro deve ter entre 1 e 20 segundos.")
    vector = _pcm_features(pcm16)
    PROFILE.parent.mkdir(parents=True, exist_ok=True)
    data = {"version": 1, "label": str(label)[:40], "sample_rate": SAMPLE_RATE,
            "vector": vector.tolist(), "threshold": SPEAKER_THRESHOLD,
            "created_at": time.time(), "method": "numpy_spectral_similarity"}
    temp = PROFILE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temp.replace(PROFILE)
    try:
        os.chmod(PROFILE, 0o600)
    except OSError:
        pass
    return {"enrolled": True, "profile_path": str(PROFILE), "label": data["label"]}




def record_recent_audio(pcm16: bytes, *, sample_rate: int = SAMPLE_RATE) -> None:
    """Keep a short in-memory tail of user microphone frames for optional checks."""
    if sample_rate != SAMPLE_RATE or not pcm16 or len(pcm16) % 2:
        return
    now = time.monotonic()
    with _RECENT_LOCK:
        _RECENT_CHUNKS.append((now, bytes(pcm16)))
        cutoff = now - _RECENT_WINDOW_SECONDS
        while _RECENT_CHUNKS and _RECENT_CHUNKS[0][0] < cutoff:
            _RECENT_CHUNKS.popleft()


def verify_recent_speaker(*, threshold: float | None = None, min_seconds: float = 1.0) -> SpeakerResult:
    """Compare the recent local/phone utterance with the enrolled local profile."""
    now = time.monotonic()
    with _RECENT_LOCK:
        chunks = [blob for stamp, blob in _RECENT_CHUNKS
                  if now - stamp <= _RECENT_WINDOW_SECONDS]
    audio = b"".join(chunks)
    required = max(1.0, min(8.0, float(min_seconds))) * SAMPLE_RATE * 2
    if len(audio) < required:
        return SpeakerResult(False, 0.0, threshold or SPEAKER_THRESHOLD, "recent_voice_sample_too_short")
    # Keep latest 8 s only. The temporary sample remains in memory.
    return verify_speaker_pcm16(audio[-(8 * SAMPLE_RATE * 2):], threshold=threshold)


def clear_recent_audio() -> None:
    with _RECENT_LOCK:
        _RECENT_CHUNKS.clear()


def enroll_from_wav(path: str | Path, *, label: str = "owner") -> dict:
    with wave.open(str(path), "rb") as wf:
        if wf.getsampwidth() != 2:
            raise ValueError("WAV precisa ser PCM16.")
        channels = wf.getnchannels()
        rate = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
    if rate != SAMPLE_RATE:
        raise ValueError("WAV precisa estar em 16000 Hz; converta localmente antes do cadastro.")
    if channels == 2:
        samples = np.frombuffer(raw, dtype=np.int16).reshape(-1, 2).mean(axis=1).astype(np.int16)
        raw = samples.tobytes()
    elif channels != 1:
        raise ValueError("WAV precisa ser mono ou estéreo.")
    return enroll_speaker(raw, label=label)


def verify_speaker_pcm16(pcm16: bytes, *, threshold: float | None = None) -> SpeakerResult:
    if not PROFILE.is_file():
        return SpeakerResult(False, 0.0, threshold or SPEAKER_THRESHOLD, "speaker_profile_missing")
    try:
        profile = json.loads(PROFILE.read_text(encoding="utf-8"))
        expected = np.asarray(profile["vector"], dtype=np.float32)
        actual = _pcm_features(pcm16)
        if expected.shape != actual.shape:
            return SpeakerResult(False, 0.0, threshold or SPEAKER_THRESHOLD, "profile_incompatible")
        score = float(np.dot(expected, actual) / ((np.linalg.norm(expected) + 1e-9) * (np.linalg.norm(actual) + 1e-9)))
        limit = float(threshold if threshold is not None else profile.get("threshold", SPEAKER_THRESHOLD))
        return SpeakerResult(score >= limit, score, limit, "match" if score >= limit else "no_match")
    except Exception as exc:
        return SpeakerResult(False, 0.0, threshold or SPEAKER_THRESHOLD,
                             f"verification_error:{type(exc).__name__}")


class WakeWordDetector:
    """Small PCM feeder around openwakeword; call feed_pcm16 from the local mic."""
    def __init__(self, model_path: str | Path | None = None, *, threshold: float = WAKE_THRESHOLD,
                 wakeword: str | None = None, on_wake: Callable[[float], None] | None = None):
        self.model_path = Path(model_path or os.getenv("JARVIS_WAKEWORD_MODEL_PATH", "")).expanduser() if (model_path or os.getenv("JARVIS_WAKEWORD_MODEL_PATH")) else None
        self.threshold = float(threshold)
        self.wakeword = wakeword
        self.on_wake = on_wake
        self.ready = False
        self.last_score = 0.0
        self._buffer = np.empty(0, dtype=np.int16)
        self._model = None
        self._last_trigger = 0.0
        self._load_error = ""
        self._load()

    def _load(self) -> None:
        try:
            from openwakeword.model import Model
            if self.model_path and not self.model_path.is_file():
                raise FileNotFoundError(f"Modelo não encontrado: {self.model_path}")
            models = [str(self.model_path)] if self.model_path else ([self.wakeword] if self.wakeword else ["hey_jarvis_v0.1"])
            self._model = Model(wakeword_models=models, inference_framework="onnx")
            self.ready = True
        except Exception as exc:
            self._load_error = f"{type(exc).__name__}: {exc}"
            self.ready = False

    def feed(self, audio) -> bool:
        """Adapter for the existing JarvisLive microphone callback."""
        try:
            pcm16 = audio.tobytes() if hasattr(audio, "tobytes") else bytes(audio)
        except Exception:
            return False
        return self.feed_pcm16(pcm16)

    def feed_pcm16(self, pcm16: bytes) -> bool:
        if not self.ready or not pcm16:
            return False
        chunk = np.frombuffer(pcm16, dtype=np.int16)
        if chunk.size == 0:
            return False
        self._buffer = np.concatenate((self._buffer, chunk))
        detected = False
        # The default openWakeWord input frame size is 80 ms at 16 kHz.
        while self._buffer.size >= 1280:
            frame, self._buffer = self._buffer[:1280], self._buffer[1280:]
            try:
                prediction = self._model.predict(frame)
                if isinstance(prediction, dict) and prediction:
                    self.last_score = max(float(v) for v in prediction.values())
                else:
                    self.last_score = 0.0
                now = time.monotonic()
                if self.last_score >= self.threshold and now - self._last_trigger >= 2.5:
                    self._last_trigger = now
                    detected = True
                    if self.on_wake:
                        self.on_wake(self.last_score)
            except Exception:
                continue
        return detected

    def status(self) -> dict:
        return {"ready": self.ready, "score": self.last_score,
                "threshold": self.threshold, "error": self._load_error}

    def close(self) -> None:
        self._buffer = np.empty(0, dtype=np.int16)
        self._model = None
        self.ready = False


def listen_local(on_wake: Callable[[float], None], *, device=None, stop_event=None) -> None:
    """Optional PC microphone loop. Runs in caller's thread; never auto-starts."""
    import sounddevice as sd
    import threading
    stop_event = stop_event or threading.Event()
    detector = WakeWordDetector(on_wake=on_wake)
    if not detector.ready:
        raise RuntimeError("openWakeWord indisponível: " + detector.status()["error"])
    def callback(indata, frames, time_info, status):
        detector.feed_pcm16(indata.tobytes())
    with sd.RawInputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                           blocksize=1280, device=device, callback=callback):
        while not stop_event.is_set():
            time.sleep(0.1)
    detector.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Cadastro local de locutor J.A.R.V.I.S.")
    parser.add_argument("--enroll", help="WAV PCM16 mono/estéreo 16 kHz para cadastrar")
    parser.add_argument("--label", default="owner")
    args = parser.parse_args()
    if args.enroll:
        print(json.dumps(enroll_from_wav(args.enroll, label=args.label), ensure_ascii=False, indent=2))
    else:
        print("Use --enroll caminho.wav para cadastrar um perfil local.")
