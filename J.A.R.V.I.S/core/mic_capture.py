"""Direct microphone capture → WAV (sounddevice / pyaudio / Win32 winmm fallback)."""
from __future__ import annotations

import struct
import sys
import time
import wave
from pathlib import Path
from typing import Any, Callable, Optional

_DEFAULT_SR = 16000


def record_wav(
    dest: str | Path,
    *,
    seconds: float = 5.0,
    sample_rate: int = _DEFAULT_SR,
    channels: int = 1,
    on_status: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Record from default input device into dest WAV (PCM16)."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    sec = max(1.0, float(seconds))

    def _say(msg: str) -> None:
        if on_status:
            try:
                on_status(msg)
            except Exception:
                pass

    _say(f"Iniciando calibração vocal, senhor. Fale normalmente por {int(sec)} segundos...")
    pcm: Optional[bytes] = None
    backend = "none"
    err: Optional[str] = None

    # 1) sounddevice
    try:
        import numpy as np
        import sounddevice as sd
        frames = int(sec * sample_rate)
        audio = sd.rec(frames, samplerate=sample_rate, channels=channels, dtype="int16")
        sd.wait()
        pcm = np.asarray(audio, dtype=np.int16).tobytes()
        backend = "sounddevice"
    except Exception as e:
        err = f"sounddevice: {type(e).__name__}: {e}"

    # 2) pyaudio
    if pcm is None:
        try:
            import pyaudio  # type: ignore
            pa = pyaudio.PyAudio()
            stream = pa.open(
                format=pyaudio.paInt16,
                channels=channels,
                rate=sample_rate,
                input=True,
                frames_per_buffer=1024,
            )
            chunks = []
            n = int(sec * sample_rate / 1024)
            for _ in range(max(1, n)):
                chunks.append(stream.read(1024, exception_on_overflow=False))
            stream.stop_stream()
            stream.close()
            pa.terminate()
            pcm = b"".join(chunks)
            backend = "pyaudio"
            err = None
        except Exception as e:
            err = (err or "") + f" | pyaudio: {type(e).__name__}"

    # 3) Windows winmm mci (ctypes)
    if pcm is None and sys.platform.startswith("win"):
        try:
            pcm = _winmm_record(dest, sec)
            if pcm is not None:
                backend = "winmm"
                err = None
                # already wrote wav via mci — ensure path
                if dest.is_file():
                    return {
                        "ok": True,
                        "path": str(dest),
                        "backend": backend,
                        "seconds": sec,
                        "sample_rate": sample_rate,
                    }
        except Exception as e:
            err = (err or "") + f" | winmm: {type(e).__name__}: {e}"

    if pcm is None:
        return {"ok": False, "error": err or "no_mic_backend", "path": str(dest)}

    with wave.open(str(dest), "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)

    _say("Amostra vocal capturada.")
    return {
        "ok": True,
        "path": str(dest),
        "backend": backend,
        "seconds": sec,
        "sample_rate": sample_rate,
        "bytes": len(pcm),
    }


def _winmm_record(dest: Path, seconds: float) -> Optional[bytes]:
    import ctypes
    from ctypes import wintypes

    winmm = ctypes.WinDLL("winmm")
    mci = winmm.mciSendStringW
    mci.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, wintypes.HANDLE]
    mci.restype = wintypes.DWORD
    buf = ctypes.create_unicode_buffer(256)
    alias = "jarvis_mic_capture"
    tmp = dest.with_suffix(".tmp.wav")
    for cmd in (
        f"open new type waveaudio alias {alias}",
        f"set {alias} time format ms bitspersample 16 channels 1 samplespersec 16000",
        f"record {alias}",
    ):
        if mci(cmd, buf, 255, 0) != 0:
            mci(f"close {alias}", buf, 255, 0)
            return None
    time.sleep(max(1.0, seconds))
    path = str(tmp).replace("\\", "/")
    for cmd in (
        f"stop {alias}",
        f'save {alias} "{path}"',
        f"close {alias}",
    ):
        mci(cmd, buf, 255, 0)
    if not tmp.is_file():
        return None
    data = tmp.read_bytes()
    # rewrite to dest via wave if needed
    tmp.replace(dest)
    # return payload without header for consistency — caller already has file
    return data


def enroll_owner_from_mic(
    *,
    seconds: float = 5.0,
    label: str = "owner",
    on_status: Optional[Callable[[str], None]] = None,
) -> dict[str, Any]:
    """Record mic → memory/biometrics/owner_voice.wav → voice profile."""
    root = Path(__file__).resolve().parents[1]
    wav_path = root / "memory" / "biometrics" / "owner_voice.wav"
    rec = record_wav(wav_path, seconds=seconds, on_status=on_status)
    if not rec.get("ok"):
        return {"ok": False, "stage": "record", **rec}
    try:
        from core import voice_auth
        result = voice_auth.enroll_from_wav(wav_path, label=label)
        return {"ok": True, "wav": str(wav_path), "enroll": result, "backend": rec.get("backend")}
    except Exception as e:
        return {"ok": False, "stage": "enroll", "error": f"{type(e).__name__}: {e}", "wav": str(wav_path)}
