"""ctypes bridge to jarvis_brain shared library (+ Python fallback)."""
from __future__ import annotations

import ctypes
import json
import sys
import time
from pathlib import Path
from typing import Any, Optional

NATIVE = Path(__file__).resolve().parent


class JarvisNativeBrain:
    def __init__(self, auto_compile: bool = True):
        self._dll = None
        self._ok = False
        self._model_path = NATIVE / "brain_model.bin"
        self._fallback = None
        if auto_compile:
            try:
                from native_brain.compile_brain import ensure_compiled
                ensure_compiled(force=False)
            except Exception as e:
                print(f"[JarvisBrain] compile skip: {e}", flush=True)
        self._load()

    def _lib_candidates(self) -> list[Path]:
        names = ["jarvis_brain.so", "jarvis_brain.dll", "jarvis_brain.dylib"]
        return [NATIVE / n for n in names]

    def _load(self) -> None:
        for path in self._lib_candidates():
            if not path.is_file():
                continue
            try:
                self._dll = ctypes.CDLL(str(path))
                self._bind()
                if self._model_path.is_file():
                    self._ok = bool(self._dll.load_model(str(self._model_path).encode("utf-8")))
                else:
                    self._ok = bool(self._dll.is_loaded())
                if self._ok or path.is_file():
                    return
            except Exception as e:
                print(f"[JarvisBrain] load {path.name}: {e}", flush=True)
                self._dll = None
        try:
            self._fallback = _PythonBrain(self._model_path)
            self._ok = self._fallback.loaded
        except Exception as e:
            print(f"[JarvisBrain] fallback: {e}", flush=True)

    def _bind(self) -> None:
        d = self._dll
        d.load_model.argtypes = [ctypes.c_char_p]
        d.load_model.restype = ctypes.c_int
        d.reload_model.argtypes = [ctypes.c_char_p]
        d.reload_model.restype = ctypes.c_int
        d.predict_intent.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
        d.predict_intent.restype = ctypes.c_float
        d.is_loaded.restype = ctypes.c_int
        if hasattr(d, "extract_entities"):
            d.extract_entities.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
            d.extract_entities.restype = ctypes.c_int
        if hasattr(d, "routine_prior"):
            d.routine_prior.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_int]
            d.routine_prior.restype = ctypes.c_float
        if hasattr(d, "check_anomaly"):
            d.check_anomaly.argtypes = [ctypes.c_float] * 8
            d.check_anomaly.restype = ctypes.c_float
        if hasattr(d, "memory_add"):
            d.memory_add.argtypes = [ctypes.c_char_p]
            d.memory_add.restype = ctypes.c_int
        if hasattr(d, "memory_search"):
            d.memory_search.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
            d.memory_search.restype = ctypes.c_float
        if hasattr(d, "brain_stats"):
            d.brain_stats.argtypes = [ctypes.c_char_p, ctypes.c_int]
            d.brain_stats.restype = ctypes.c_int

    @property
    def ready(self) -> bool:
        return self._ok

    def reload(self) -> bool:
        if self._dll is not None and self._model_path.is_file():
            self._ok = bool(self._dll.reload_model(str(self._model_path).encode("utf-8")))
            return self._ok
        self._load()
        return self._ok

    def predict(self, text: str) -> tuple[str, float]:
        if not text or not self._ok:
            return "", 0.0
        if self._dll is not None:
            buf = ctypes.create_string_buffer(128)
            conf = float(self._dll.predict_intent(text.encode("utf-8"), buf, 128))
            return buf.value.decode("utf-8", errors="replace"), conf
        return self._fallback.predict(text) if self._fallback else ("", 0.0)

    def entities(self, text: str) -> dict[str, Any]:
        if self._dll is not None and hasattr(self._dll, "extract_entities"):
            buf = ctypes.create_string_buffer(512)
            self._dll.extract_entities(text.encode("utf-8"), buf, 512)
            try:
                return json.loads(buf.value.decode("utf-8") or "{}")
            except Exception:
                return {}
        return _py_entities(text)

    def routine(self, hour: int | None = None, weekday: int | None = None) -> tuple[str, float]:
        from datetime import datetime
        now = datetime.now()
        h = hour if hour is not None else now.hour
        w = weekday if weekday is not None else now.weekday()
        if self._dll is not None and hasattr(self._dll, "routine_prior"):
            buf = ctypes.create_string_buffer(256)
            p = float(self._dll.routine_prior(int(h), int(w), buf, 256))
            return buf.value.decode("utf-8", errors="replace"), p
        return "Sistemas em espera, senhor.", 0.3

    def anomaly(self, cpu=0, ram=0, net_in=0, net_out=0, proc=0, disk=0, gpu=0, temp=0) -> float:
        if self._dll is not None and hasattr(self._dll, "check_anomaly"):
            return float(self._dll.check_anomaly(
                float(cpu), float(ram), float(net_in), float(net_out),
                float(proc), float(disk), float(gpu), float(temp)))
        return 0.0

    def memory_add(self, text: str) -> bool:
        if self._dll is not None and hasattr(self._dll, "memory_add"):
            return bool(self._dll.memory_add(text.encode("utf-8")))
        return False

    def memory_search(self, query: str) -> tuple[str, float]:
        if self._dll is not None and hasattr(self._dll, "memory_search"):
            buf = ctypes.create_string_buffer(256)
            score = float(self._dll.memory_search(query.encode("utf-8"), buf, 256))
            return buf.value.decode("utf-8", errors="replace"), score
        return "", 0.0

    def stats(self) -> dict[str, Any]:
        if self._dll is not None and hasattr(self._dll, "brain_stats"):
            buf = ctypes.create_string_buffer(512)
            self._dll.brain_stats(buf, 512)
            try:
                return json.loads(buf.value.decode("utf-8") or "{}")
            except Exception:
                pass
        return {"loaded": self._ok, "backend": "dll" if self._dll else "python"}

    def benchmark(self, text: str = "abrir configuracoes", n: int = 1000) -> dict[str, Any]:
        if not self._ok:
            return {"ok": False, "error": "not_loaded"}
        t0 = time.perf_counter()
        label, conf = "", 0.0
        for _ in range(n):
            label, conf = self.predict(text)
        ms = (time.perf_counter() - t0) * 1000.0 / n
        return {
            "ok": True,
            "avg_ms": round(ms, 4),
            "avg_us": round(ms * 1000, 2),
            "n": n,
            "label": label,
            "conf": conf,
            "backend": "dll" if self._dll else "python",
        }


def _py_entities(text: str) -> dict[str, Any]:
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    out: dict[str, Any] = {}
    for room in ("sala", "quarto", "cozinha", "banheiro", "escritorio", "garagem"):
        if room in t:
            out["room"] = room
            break
    for app in ("chrome", "firefox", "edge", "notepad", "code", "calc"):
        if app in t:
            out["app"] = app
            break
    m = re.search(r"(\d+(?:\.\d+)?)", t)
    if m:
        out["number"] = m.group(1)
    return out


class _PythonBrain:
    def __init__(self, path: Path):
        self.loaded = False
        if not path.is_file():
            return
        import struct
        import numpy as np
        with open(path, "rb") as f:
            magic, ver = struct.unpack("<II", f.read(8))
            if magic != 0x4A42524E:
                return
            V, C, H = struct.unpack("<iii", f.read(12))
            vocab = []
            for _ in range(V):
                (ln,) = struct.unpack("<H", f.read(2))
                vocab.append(f.read(ln).decode("utf-8"))
            labels = []
            for _ in range(C):
                (ln,) = struct.unpack("<H", f.read(2))
                labels.append(f.read(ln).decode("utf-8"))
            W1 = np.frombuffer(f.read(H * V * 4), dtype=np.float32).reshape(H, V).copy()
            b1 = np.frombuffer(f.read(H * 4), dtype=np.float32).copy()
            W2 = np.frombuffer(f.read(C * H * 4), dtype=np.float32).reshape(C, H).copy()
            b2 = np.frombuffer(f.read(C * 4), dtype=np.float32).copy()
        self.vocab, self.labels = vocab, labels
        self.tok2i = {t: i for i, t in enumerate(vocab)}
        self.W1, self.b1, self.W2, self.b2 = W1, b1, W2, b2
        self.loaded = True

    def predict(self, text: str) -> tuple[str, float]:
        import re
        import unicodedata
        import numpy as np
        t = unicodedata.normalize("NFKD", text or "")
        t = "".join(c for c in t if not unicodedata.combining(c)).lower()
        t = re.sub(r"[^a-z0-9\s]", " ", t)
        toks = [w for w in t.split() if len(w) >= 2]
        x = np.zeros(len(self.vocab), dtype=np.float32)
        for w in toks:
            i = self.tok2i.get(w)
            if i is not None:
                x[i] += 1.0
        n = float(np.linalg.norm(x))
        if n > 1e-8:
            x /= n
        h = np.maximum(self.W1 @ x + self.b1, 0)
        logits = self.W2 @ h + self.b2
        logits -= logits.max()
        p = np.exp(logits)
        p /= p.sum()
        i = int(p.argmax())
        return self.labels[i], float(p[i])


_brain: Optional[JarvisNativeBrain] = None


def get_brain() -> JarvisNativeBrain:
    global _brain
    if _brain is None:
        _brain = JarvisNativeBrain(auto_compile=True)
    return _brain
