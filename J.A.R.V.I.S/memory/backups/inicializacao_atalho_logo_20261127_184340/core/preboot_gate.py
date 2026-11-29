from __future__ import annotations

import getpass
import hashlib
import os
import re
import threading
import time
import unicodedata

DEFAULT_PLAIN = "123gui834"
DEFAULT_HASH = "79d8d70cc2b3d9cf76d36ea9d91557e5c60058e1e9dd9d3a819aa86b15e7930d"
MAX_ATTEMPTS = 3
_validated = False
_lock = threading.Lock()
_voice_model = None


def _sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def expected_hash() -> str:
    """Use hash configured for boot, or the same plaintext key as owner_gate."""
    h = (os.getenv("JARVIS_BOOT_PASSWORD_HASH") or "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{64}", h):
        return h
    plain = (os.getenv("JARVIS_MASTER_PASSWORD") or os.getenv("JARVIS_BOOT_PASSWORD") or "").strip()
    return _sha256(plain) if plain else DEFAULT_HASH


def password_ok(candidate: str | None) -> bool:
    return bool(candidate) and _sha256(str(candidate).strip()) == expected_hash()


def is_validated() -> bool:
    return _validated


# JARVIS_MASTER_KEY_VOICE_V2
_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "um": "1", "uma": "1",
    "dois": "2", "duas": "2", "tres": "3", "três": "3",
    "quatro": "4", "cinco": "5", "seis": "6", "sete": "7",
    "oito": "8", "nove": "9",
}


def normalize_voice_password(transcript: str | None) -> str:
    """Normalize spoken Portuguese digits and preserve spoken letters."""
    if not transcript:
        return ""
    value = unicodedata.normalize("NFKC", str(transcript)).strip().casefold()
    value = re.sub(
        r"^(?:(?:a|minha)\s+)?(?:senha|chave(?:\s+mestra)?)\s*(?:(?:e|eh|é)\s*)?",
        "", value, count=1,
    )
    value = value.strip().strip(".,;:!? ")
    tokens = re.split(r"[\s-]+", value)
    normalized = []
    for token in tokens:
        token = token.strip(".,;:!?")
        if token:
            normalized.append(_DIGIT_WORDS.get(token, token))
    candidate = "".join(normalized)
    return candidate if re.fullmatch(r"[a-z0-9]+", candidate) else ""


def _configured_input_device():
    """Try the project's selected input device; fall back to system default."""
    try:
        from memory.config_manager import get_input_device
        from core import audio_devices
        name = get_input_device()
        if name:
            return audio_devices.resolve(name, "input")
    except Exception:
        pass
    return None


def _record_voice_samples(duration: float = 6.0):
    import numpy as np
    import sounddevice as sd

    preferred = _configured_input_device()
    devices = [preferred, None] if preferred is not None else [None]
    last_error = None
    for device in devices:
        chunks = []

        def callback(indata, _frames, _time_info, _status):
            chunks.append(indata[:, 0].copy())

        try:
            with sd.InputStream(
                samplerate=16000, channels=1, dtype="float32", blocksize=1024,
                device=device, callback=callback,
            ):
                print("[PREBOOT] Fale a chave mestra agora, dígito por dígito. (6 segundos)", flush=True)
                time.sleep(duration)
            if not chunks:
                raise RuntimeError("nenhum áudio foi capturado")
            samples = np.concatenate(chunks).astype(np.float32, copy=False)
            if samples.size < 8000 or float(np.max(np.abs(samples))) < 0.002:
                raise RuntimeError("áudio muito baixo ou vazio")
            return samples
        except Exception as exc:
            last_error = exc
            if device is None:
                break
    raise RuntimeError(f"microfone indisponível ({type(last_error).__name__})")


def _transcribe_voice_password(samples) -> str:
    """Use only a locally available faster-whisper model; never download."""
    global _voice_model
    if _voice_model is None:
        from faster_whisper import WhisperModel
        stt_cfg = {}
        try:
            from memory.config_manager import load_api_keys
            full_cfg = load_api_keys()
            stt_cfg = (
                full_cfg.get("providers", {}).get("creds", {}).get("stt_whisper", {})
                if isinstance(full_cfg, dict) else {}
            )
        except Exception:
            stt_cfg = {}
        model_name = (
            os.getenv("JARVIS_PREBOOT_STT_MODEL")
            or stt_cfg.get("model_size") or stt_cfg.get("model") or "base"
        ).strip()
        device = (os.getenv("JARVIS_PREBOOT_STT_DEVICE") or stt_cfg.get("device") or "cpu").strip().lower()
        if device not in ("cpu", "cuda", "auto"):
            device = "cpu"
        compute_type = (
            os.getenv("JARVIS_PREBOOT_STT_COMPUTE")
            or stt_cfg.get("compute_type") or ("float16" if device == "cuda" else "int8")
        ).strip()
        download_root = stt_cfg.get("download_root") or None
        _voice_model = WhisperModel(
            model_name, device=device, compute_type=compute_type,
            cpu_threads=max(1, min(4, (os.cpu_count() or 4) // 2)),
            download_root=download_root, local_files_only=True,
        )
    segments, _info = _voice_model.transcribe(
        samples, language="pt", beam_size=1, best_of=1, vad_filter=False,
        condition_on_previous_text=False, without_timestamps=True,
    )
    transcript = " ".join(segment.text.strip() for segment in segments).strip()
    return normalize_voice_password(transcript)


def _voice_password() -> str:
    return _transcribe_voice_password(_record_voice_samples())


def _read_password(attempt: int) -> str:
    while True:
        try:
            mode = input(f"[PREBOOT] Chave mestra ({attempt}/{MAX_ATTEMPTS}) — [T]exto ou [V]oz: ").strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return ""
        if mode in ("", "t", "texto", "text", "teclado"):
            try:
                return getpass.getpass("[PREBOOT] Digite a chave mestra: ").strip()
            except (EOFError, KeyboardInterrupt):
                return ""
        if mode in ("v", "voz", "voice", "falar"):
            try:
                candidate = _voice_password()
                if candidate:
                    print("[PREBOOT] Áudio reconhecido; validando chave...", flush=True)
                    return candidate
                print("[PREBOOT] Não reconheci uma chave alfanumérica. Tente novamente ou escolha T.", flush=True)
            except Exception as exc:
                print(
                    "[PREBOOT] Entrada por voz indisponível "
                    f"({type(exc).__name__}). Escolha T para digitar ou V para tentar novamente.",
                    flush=True,
                )
            continue
        print("[PREBOOT] Opção inválida. Digite T ou V.", flush=True)


def run_preboot_gate(*, force: bool = False) -> bool:
    """Exige a senha mestra antes de iniciar o J.A.R.V.I.S."""
    global _validated

    with _lock:
        if _validated and not force:
            return True

        # A autenticação de inicialização não aceita bypass por variável de ambiente.
        _validated = False
        print("\n[PREBOOT] Autenticação obrigatória para iniciar o J.A.R.V.I.S.")

        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
              candidate = input(
    f"[PREBOOT] Digite a senha mestra ({attempt}/{MAX_ATTEMPTS}): "
).strip()
            except (EOFError, KeyboardInterrupt):
                print("\n[PREBOOT] Autenticação cancelada. Inicialização bloqueada.")
                return False
            except Exception as exc:
                print(f"[PREBOOT] Não foi possível ler a senha: {exc}")
                return False

            if password_ok(candidate):
                _validated = True
                print("[PREBOOT] autenticação aprovada")
                return True

            print("[PREBOOT] senha incorreta")

        print("[PREBOOT] limite de tentativas atingido. Inicialização bloqueada.")
        return False

# JARVIS_MASTER_KEY_ON_DEMAND_V3_2

def run_preboot_gate_ui(ui, *, max_attempts: int = MAX_ATTEMPTS) -> bool:
    """Require the master key through the already-open J.A.R.V.I.S. UI.

    The user may type the key or explicitly choose voice input. Voice capture
    and transcription stay local and use the existing faster-whisper setup.
    No runtime actions/services are started until this function returns True.
    """
    global _validated

    with _lock:
        _validated = False

    feedback = ""
    for attempt in range(1, max(1, int(max_attempts)) + 1):
        detail = (
            "A senha mestra é obrigatória para liberar o J.A.R.V.I.S. "
            "Digite no campo ou clique em FALAR SENHA. "
            f"Tentativa {attempt}/{max_attempts}."
        )
        if feedback:
            detail = f"{feedback}\n{detail}"

        try:
            choice = ui.request_startup_password(
                timeout=600.0,
                title="Autenticação de inicialização",
                detail=detail,
            )
        except Exception as exc:
            print(f"[PREBOOT] Não foi possível abrir a autenticação na UI: {type(exc).__name__}")
            return False

        if choice is None:
            print("[PREBOOT] Tempo de autenticação esgotado. Inicialização bloqueada.")
            return False

        mode = str(choice.get("mode") or "cancel").strip().lower()
        if mode == "cancel":
            print("[PREBOOT] Autenticação cancelada. Inicialização bloqueada.")
            return False

        candidate = ""
        if mode == "text":
            candidate = str(choice.get("password") or "").strip()
        elif mode == "voice":
            try:
                try:
                    ui.write_log("SYS: Fale sua senha mestra agora, de forma clara e em sequência.")
                except Exception:
                    pass
                candidate = _voice_password()
            except Exception as exc:
                print(f"[PREBOOT] Entrada por voz indisponível: {type(exc).__name__}")
                feedback = "Não foi possível reconhecer a voz. Tente novamente por texto ou voz."
                continue
        else:
            feedback = "Método de autenticação inválido. Tente novamente."
            continue

        if password_ok(candidate):
            with _lock:
                _validated = True
            print("[PREBOOT] autenticação aprovada pela UI", flush=True)
            try:
                ui.write_log("SYS: Autenticação aprovada. Inicialização liberada.")
            except Exception:
                pass
            return True

        feedback = "Senha incorreta. Acesso não liberado."
        print(f"[PREBOOT] senha incorreta ({attempt}/{max_attempts})", flush=True)

    print("[PREBOOT] limite de tentativas atingido. Inicialização bloqueada.", flush=True)
    return False

