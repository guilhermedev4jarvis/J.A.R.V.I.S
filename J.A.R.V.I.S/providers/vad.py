"""Optional streaming Silero VAD with a safe energy fallback.

Silero is loaded lazily so the normal install does not pull in PyTorch or a
model download. The caller can keep its existing adaptive-RMS detector when
``is_speech`` returns ``None`` (backend unavailable or inference failure).
"""
from __future__ import annotations

import threading
from typing import Optional


class SileroVAD:
    def __init__(self, threshold: float = 0.55, sample_rate: int = 16000) -> None:
        if not 0.0 < float(threshold) < 1.0:
            raise ValueError("threshold must be between 0 and 1")
        if sample_rate not in (8000, 16000):
            raise ValueError("Silero VAD supports 8000 or 16000 Hz")
        self.threshold = float(threshold)
        self.sample_rate = int(sample_rate)
        self._model = None
        self._torch = None
        self._lock = threading.Lock()
        self.available = False
        self.error = ""

    def _load(self) -> bool:
        if self._model is not None:
            return True
        if self.error:
            return False
        with self._lock:
            if self._model is not None:
                return True
            try:
                import torch
                from silero_vad import load_silero_vad
                model = load_silero_vad(onnx=False)
                model.eval()
                self._torch = torch
                self._model = model
                self.available = True
                return True
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {exc}"
                self.available = False
                return False

    def reset(self) -> None:
        """Clear recurrent state between utterances when supported by model."""
        if self._model is not None:
            try:
                reset = getattr(self._model, "reset_states", None)
                if callable(reset):
                    reset()
            except Exception as exc:
                self.error = f"VAD reset: {type(exc).__name__}: {exc}"

    def is_speech(self, pcm: bytes) -> Optional[bool]:
        """Classify 16-bit mono PCM. None means caller should use its fallback."""
        if not pcm or not self._load():
            return None
        try:
            import numpy as np
            samples = np.frombuffer(pcm[:len(pcm) - (len(pcm) % 2)], dtype="<i2")
            if samples.size < 256:
                return None
            samples = samples.astype(np.float32) / 32768.0
            # Silero's streaming model accepts 512 samples at 16 kHz (256 at
            # 8 kHz). Pad the final short frame to avoid losing trailing speech.
            frame_size = 512 if self.sample_rate == 16000 else 256
            peak = 0.0
            for start in range(0, samples.size, frame_size):
                frame = samples[start:start + frame_size]
                if frame.size == 0:
                    continue
                if frame.size < frame_size:
                    frame = np.pad(frame, (0, frame_size - frame.size))
                tensor = self._torch.from_numpy(frame.copy()).unsqueeze(0)
                with self._torch.inference_mode():
                    score = float(self._model(tensor, self.sample_rate).item())
                peak = max(peak, score)
            return peak >= self.threshold
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"
            self.available = False
            return None


__all__ = ["SileroVAD"]
