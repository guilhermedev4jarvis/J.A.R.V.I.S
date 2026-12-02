"""ctypes bridge to jarvis_brain shared library (+ Python fallback)."""
from __future__ import annotations

import ctypes
import json
import os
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
        self._memory_path = NATIVE / "brain_memory.bin"
        self._knowledge_path = NATIVE / "brain_knowledge.bin"
        self._fallback = None
        self._auto_compile = auto_compile
        if auto_compile:
            try:
                from native_brain.compile_brain import ensure_compiled
                ensure_compiled(force=False)
            except Exception as e:
                print(f"[JarvisBrain] compile skip: {e}", flush=True)
        self._load()

    def _lib_candidates(self) -> list[Path]:
        if sys.platform.startswith("win"):
            names = ["jarvis_brain.dll", "jarvis_brain.so", "jarvis_brain.dylib"]
        elif sys.platform == "darwin":
            names = ["jarvis_brain.dylib", "jarvis_brain.so", "jarvis_brain.dll"]
        else:
            names = ["jarvis_brain.so", "jarvis_brain.dll", "jarvis_brain.dylib"]
        return [NATIVE / n for n in names]

    def _unload_library(self) -> None:
        library = self._dll
        self._dll = None
        if library is not None and os.name == "nt":
            kernel32 = ctypes.windll.kernel32
            kernel32.FreeLibrary.argtypes = [ctypes.c_void_p]
            kernel32.FreeLibrary.restype = ctypes.c_int
            if not kernel32.FreeLibrary(ctypes.c_void_p(library._handle)):
                raise ctypes.WinError()

    def _load(self) -> None:
        for path in self._lib_candidates():
            if not path.is_file():
                continue
            try:
                self._dll = ctypes.CDLL(str(path))
                self._bind()
                if self._model_path.is_file():
                    self._ok = bool(self._dll.load_model(os.fsencode(self._model_path)))
                else:
                    self._ok = bool(self._dll.is_loaded())
                if self._ok:
                    if self._memory_path.is_file() and hasattr(self._dll, "memory_load"):
                        if not self._dll.memory_load(os.fsencode(self._memory_path)):
                            print("[JarvisBrain] saved native memory could not be loaded", flush=True)
                    if self._knowledge_path.is_file() and hasattr(self._dll, "kb_load"):
                        if not self._dll.kb_load(os.fsencode(self._knowledge_path)):
                            print("[JarvisBrain] native knowledge base could not be loaded", flush=True)
                    return
                self._unload_library()
            except Exception as e:
                print(f"[JarvisBrain] load {path.name}: {e}", flush=True)
                try:
                    self._unload_library()
                except Exception as unload_error:
                    print(f"[JarvisBrain] unload {path.name}: {unload_error}", flush=True)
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
        if hasattr(d, "predict_multi_intent"):
            d.predict_multi_intent.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int]
            d.predict_multi_intent.restype = ctypes.c_int
        if hasattr(d, "generate_response"):
            d.generate_response.argtypes = [
                ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int,
            ]
            d.generate_response.restype = ctypes.c_int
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
        if hasattr(d, "memory_search_topk"):
            d.memory_search_topk.argtypes = [
                ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_int,
            ]
            d.memory_search_topk.restype = ctypes.c_int
        if hasattr(d, "memory_save"):
            d.memory_save.argtypes = [ctypes.c_char_p]
            d.memory_save.restype = ctypes.c_int
        if hasattr(d, "memory_load"):
            d.memory_load.argtypes = [ctypes.c_char_p]
            d.memory_load.restype = ctypes.c_int
        for name in ("kb_add", "kb_save", "kb_load"):
            if hasattr(d, name):
                function = getattr(d, name)
                function.argtypes = [ctypes.c_char_p]
                function.restype = ctypes.c_int
        if hasattr(d, "brain_stats"):
            d.brain_stats.argtypes = [ctypes.c_char_p, ctypes.c_int]
            d.brain_stats.restype = ctypes.c_int

    @property
    def ready(self) -> bool:
        return self._ok

    def reload(self) -> bool:
        memory_saved = True
        if self._dll is not None and hasattr(self._dll, "memory_save"):
            memory_saved = bool(self._dll.memory_save(os.fsencode(self._memory_path)))
        try:
            self._unload_library()
        except Exception as e:
            print(f"[JarvisBrain] unload before reload: {e}", flush=True)
            return False
        if not memory_saved:
            print("[JarvisBrain] memory could not be saved before reload", flush=True)
            return False
        if self._auto_compile:
            try:
                from native_brain.compile_brain import ensure_compiled
                ensure_compiled(force=False)
            except Exception as e:
                print(f"[JarvisBrain] compile during reload: {e}", flush=True)
        self._ok = False
        self._load()
        return self._ok

    def predict(self, text: str) -> tuple[str, float]:
        if not text or not self._ok:
            return "", 0.0
        if self._dll is not None:
            buf = ctypes.create_string_buffer(128)
            conf = float(self._dll.predict_intent(text.encode("utf-8"), buf, 128))
            reply = buf.value.decode("utf-8", errors="replace")
        if "Não encontrei dados confiáveis" in reply or "Ainda não encontrei conteúdo" in reply:
            try:
                from native_brain.background_research import search_and_learn_async
                started = search_and_learn_async(query)
                if started:
                    return (
                        f"{reply.split('.')[0]}. Iniciei uma pesquisa em segundo plano "
                        f"em fontes confiáveis e já trago os resultados, senhor."
                    )
            except Exception:
                pass
        return reply, conf
        return self._fallback.predict(text) if self._fallback else ("", 0.0)

    def generate_response(self, query: str, context_json: str = "") -> str:
        if not query or self._dll is None or not hasattr(self._dll, "generate_response"):
            return ""
        output = ctypes.create_string_buffer(8192)
        context = context_json.encode("utf-8") if context_json else None
        result = self._dll.generate_response(
            query.encode("utf-8"), context, output, len(output),
        )
        return output.value.decode("utf-8", errors="replace") if result else ""

    def predict_multi_intent(self, text: str) -> dict[str, Any]:
        if not text or self._dll is None or not hasattr(self._dll, "predict_multi_intent"):
            return {"intents": []}
        output = ctypes.create_string_buffer(8192)
        result = self._dll.predict_multi_intent(text.encode("utf-8"), output, len(output))
        if result <= 0:
            return {"intents": []}
        payload = json.loads(output.value.decode("utf-8"))
        if not isinstance(payload, dict) or not isinstance(payload.get("intents"), list):
            raise ValueError("Formato inválido retornado por predict_multi_intent")
        return payload

    def kb_add(self, text: str) -> int:
        if not text or self._dll is None or not hasattr(self._dll, "kb_add"):
            return 0
        return int(self._dll.kb_add(text.encode("utf-8")))

    def kb_save(self, path: str | Path | None = None) -> bool:
        if self._dll is None or not hasattr(self._dll, "kb_save"):
            return False
        target = Path(path) if path is not None else self._knowledge_path
        return bool(self._dll.kb_save(os.fsencode(target)))

    def kb_load(self, path: str | Path | None = None) -> bool:
        if self._dll is None or not hasattr(self._dll, "kb_load"):
            return False
        target = Path(path) if path is not None else self._knowledge_path
        return bool(self._dll.kb_load(os.fsencode(target)))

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

    def memory_search_topk(self, query: str, k: int = 5) -> list[dict[str, Any]]:
        if not query or self._dll is None or not hasattr(self._dll, "memory_search_topk"):
            return []
        output = ctypes.create_string_buffer(16384)
        count = int(self._dll.memory_search_topk(
            query.encode("utf-8"), max(1, min(int(k), 32)), output, len(output),
        ))
        if count <= 0:
            return []
        payload = json.loads(output.value.decode("utf-8"))
        memories = payload.get("memories") if isinstance(payload, dict) else None
        if not isinstance(memories, list) or len(memories) != count:
            raise ValueError("Formato inválido retornado por memory_search_topk")
        if any(not isinstance(item, dict) or not isinstance(item.get("text"), str) or
               not isinstance(item.get("score"), (int, float)) for item in memories):
            raise ValueError("Entrada inválida retornada por memory_search_topk")
        return memories

    def memory_save(self, path: str | Path | None = None) -> bool:
        if self._dll is None or not hasattr(self._dll, "memory_save"):
            return False
        target = Path(path) if path is not None else self._memory_path
        return bool(self._dll.memory_save(os.fsencode(target)))

    def memory_load(self, path: str | Path | None = None) -> bool:
        if self._dll is None or not hasattr(self._dll, "memory_load"):
            return False
        target = Path(path) if path is not None else self._memory_path
        return bool(self._dll.memory_load(os.fsencode(target)))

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
        self.idf = None
        if not path.is_file():
            return
        import struct
        import numpy as np
        with open(path, "rb") as f:
            def read_exact(size: int) -> bytes:
                data = f.read(size)
                if len(data) != size:
                    raise ValueError("Arquivo brain_model.bin truncado")
                return data

            magic, ver = struct.unpack("<II", read_exact(8))
            if magic != 0x4A42524E or ver not in (1, 2, 3):
                return
            V, C, H = struct.unpack("<iii", read_exact(12))
            if V <= 0 or C <= 0 or H <= 0:
                raise ValueError("Dimensões inválidas em brain_model.bin")
            vocab = []
            for _ in range(V):
                (ln,) = struct.unpack("<H", read_exact(2))
                vocab.append(read_exact(ln).decode("utf-8"))
            labels = []
            for _ in range(C):
                (ln,) = struct.unpack("<H", read_exact(2))
                labels.append(read_exact(ln).decode("utf-8"))
            W1 = np.frombuffer(read_exact(H * V * 4), dtype=np.float32).reshape(H, V).copy()
            b1 = np.frombuffer(read_exact(H * 4), dtype=np.float32).copy()
            W2 = np.frombuffer(read_exact(C * H * 4), dtype=np.float32).reshape(C, H).copy()
            b2 = np.frombuffer(read_exact(C * 4), dtype=np.float32).copy()
            if ver >= 2:
                has_ae = ver >= 3
                if ver == 2:
                    has_ae = bool(f.read(1))
                    if has_ae:
                        f.seek(-1, os.SEEK_CUR)
                if has_ae:
                    read_exact((32 + 4 + 32 + 8 + 1) * 4)
            if ver >= 3:
                self.idf = np.frombuffer(read_exact(V * 4), dtype=np.float32).copy()
            if f.read(1):
                raise ValueError("Dados excedentes em brain_model.bin")
        self.vocab, self.labels = vocab, labels
        self.tok2i = {t: i for i, t in enumerate(vocab)}
        self.W1, self.b1, self.W2, self.b2 = W1, b1, W2, b2
        self.loaded = True

    def predict(self, text: str) -> tuple[str, float]:
        import re
        import unicodedata
        import numpy as np
        stop = {
            "o", "a", "os", "as", "um", "uma", "de", "da", "do", "das", "dos", "e", "ou", "em",
            "no", "na", "nos", "nas", "por", "para", "com", "sem", "que", "se", "ao", "aos",
            "pra", "pro", "me", "meu", "minha", "eu", "voce", "ele", "ela", "isso", "jarvis",
            "ei", "hey", "ola", "favor", "senhor", "sr", "please", "the", "to", "for", "with",
        }
        t = unicodedata.normalize("NFKD", text or "")
        t = "".join(c for c in t if not unicodedata.combining(c)).lower()
        t = re.sub(r"[^a-z0-9\s]", " ", t)
        toks = [w for w in t.split() if len(w) >= 2 and w not in stop]
        features = list(toks)
        features.extend(f"{toks[i - 1]}_{toks[i]}" for i in range(1, len(toks)))
        x = np.zeros(len(self.vocab), dtype=np.float32)
        for feature in features:
            i = self.tok2i.get(feature)
            if i is not None:
                x[i] += self.idf[i] if self.idf is not None else 1.0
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
