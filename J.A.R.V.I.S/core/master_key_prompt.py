# -*- coding: utf-8 -*-
"""Entrada local e sob demanda da chave mestra por voz."""
from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unicodedata
from pathlib import Path

_DIGITS = {
    "zero": "0", "oh": "0", "um": "1", "uma": "1",
    "dois": "2", "duas": "2", "tres": "3", "três": "3",
    "quatro": "4", "cinco": "5", "seis": "6", "sete": "7",
    "oito": "8", "nove": "9",
}
_WHISPER_MODEL = None
_WHISPER_MODEL_KEY = None


def normalize_voice_password(transcript: str | None) -> str:
    """Convert spoken Portuguese digits and spaced alphanumerics to one token."""
    if not transcript:
        return ""
    value = unicodedata.normalize("NFKC", str(transcript)).strip().casefold()
    value = re.sub(
        r"^(?:(?:a|minha)\s+)?(?:senha|chave(?:\s+mestra)?)\s*(?:(?:e|eh|é)\s*)?",
        "", value, count=1,
    )
    value = value.strip().strip(".,;:!? ")
    tokens = re.split(r"[\s-]+", value)
    result = []
    for token in tokens:
        token = token.strip(".,;:!?\"'")
        if token:
            result.append(_DIGITS.get(token, token))
    candidate = "".join(result)
    return candidate if re.fullmatch(r"[a-z0-9]+", candidate) else ""


def transcribe_pcm(chunks, sample_rate: int = 16000) -> str:
    """Transcribe in-memory PCM with a cached local faster-whisper model."""
    import numpy as np
    from faster_whisper import WhisperModel
    global _WHISPER_MODEL, _WHISPER_MODEL_KEY

    if not chunks:
        return ""
    arrays = [np.asarray(chunk) for chunk in chunks if chunk is not None]
    if not arrays:
        return ""
    pcm = np.concatenate(arrays, axis=0)
    if pcm.ndim > 1:
        pcm = pcm.mean(axis=1)
    if pcm.dtype == np.int16:
        audio = pcm.astype(np.float32) / 32768.0
    else:
        audio = pcm.astype(np.float32, copy=False)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 1.5:
            audio = audio / 32768.0
    if sample_rate != 16000:
        duration = len(audio) / float(sample_rate)
        n_out = max(1, int(duration * 16000))
        x_old = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=n_out, endpoint=False)
        audio = np.interp(x_new, x_old, audio).astype(np.float32)
    if audio.size < 4000 or float(np.max(np.abs(audio))) < 0.002:
        return ""

    cfg = {}
    try:
        from memory.config_manager import load_api_keys
        raw = load_api_keys()
        if isinstance(raw, dict):
            cfg = raw.get("providers", {}).get("creds", {}).get("stt_whisper", {}) or {}
    except Exception:
        cfg = {}
    model_name = (os.getenv("JARVIS_PREBOOT_STT_MODEL")
                  or cfg.get("model_size") or cfg.get("model") or "base").strip()
    device = (os.getenv("JARVIS_PREBOOT_STT_DEVICE") or cfg.get("device") or "cpu").strip().lower()
    if device not in ("cpu", "cuda", "auto"):
        device = "cpu"
    compute_type = (os.getenv("JARVIS_PREBOOT_STT_COMPUTE")
                    or cfg.get("compute_type") or ("float16" if device == "cuda" else "int8")).strip()
    kwargs = {
        "device": device,
        "compute_type": compute_type,
        "cpu_threads": max(1, min(4, (os.cpu_count() or 4) // 2)),
        "local_files_only": True,
    }
    if cfg.get("download_root"):
        kwargs["download_root"] = cfg["download_root"]
    model_key = (model_name, device, compute_type, str(cfg.get("download_root") or ""))
    if _WHISPER_MODEL is None or _WHISPER_MODEL_KEY != model_key:
        _WHISPER_MODEL = WhisperModel(model_name, **kwargs)
        _WHISPER_MODEL_KEY = model_key
    model = _WHISPER_MODEL
    segments, _info = model.transcribe(
        audio, language="pt", beam_size=1, best_of=1, vad_filter=True,
        condition_on_previous_text=False, without_timestamps=True,
    )
    transcript = " ".join(segment.text.strip() for segment in segments).strip()
    return normalize_voice_password(transcript)


def speak_prompt(text: str) -> None:
    """Speak the challenge locally with Windows SAPI; no cloud/API request."""
    import winsound
    import wave
    import numpy as np
    import sounddevice as sd

    # Prefer the output endpoint configured for J.A.R.V.I.S.; fall back to the
    # Windows default only when that endpoint cannot be resolved.
    try:
        from memory.config_manager import get_output_device
        from core import audio_devices
        output_device = audio_devices.resolve(get_output_device(), "output")
    except Exception:
        output_device = None

    with tempfile.TemporaryDirectory(prefix="jarvis_master_prompt_") as td:
        text_path = Path(td) / "prompt.txt"
        wav_path = Path(td) / "prompt.wav"
        text_path.write_text(text, encoding="utf-8")
        txt = str(text_path).replace("'", "''")
        wav = str(wav_path).replace("'", "''")
        script = (
            "Add-Type -AssemblyName System.Speech;"
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
            f"$t = [System.IO.File]::ReadAllText('{txt}', [System.Text.Encoding]::UTF8);"
            f"$s.SetOutputToWaveFile('{wav}');$s.Speak($t);$s.Dispose();"
        )
        ps = "powershell.exe"
        result = subprocess.run(
            [ps, "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, timeout=25,
        )
        if result.returncode != 0 or not wav_path.is_file():
            raise RuntimeError("Windows speech synthesizer unavailable")
        with wave.open(str(wav_path), "rb") as wf:
            channels = wf.getnchannels()
            rate = wf.getframerate()
            width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if width == 2:
            samples = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        elif width == 4:
            samples = np.frombuffer(frames, dtype=np.int32).astype(np.float32) / 2147483648.0
        else:
            raise RuntimeError("unsupported Windows speech WAV format")
        if channels > 1:
            samples = samples.reshape(-1, channels)
        try:
            sd.play(samples, rate, device=output_device)
            sd.wait()
        except Exception:
            # The Windows default endpoint is the last resort.
            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME)
