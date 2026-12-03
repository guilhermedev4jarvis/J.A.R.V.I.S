from __future__ import annotations
import json, queue, secrets, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

def _wasapi_loopback_settings(sd):
    """Compatível com várias versões do sounddevice/PortAudio."""
    try:
        return sd.WasapiSettings(loopback=True)
    except TypeError:
        pass
    # builds sem o kw loopback: tenta exclusive=False e deixa o device loopback resolver
    try:
        return sd.WasapiSettings(exclusive=False)
    except TypeError:
        try:
            return sd.WasapiSettings()
        except Exception:
            return None
    except Exception:
        return None


def start(project_root: Path, logger=print):
    path = project_root / "config" / "api_keys.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    if not cfg.get("audio_stream_enabled", False): return None
    token = str(cfg.get("audio_stream_token", ""))
    if len(token) < 24:
        token = secrets.token_urlsafe(32)
        cfg["audio_stream_token"] = token
        temp = path.with_suffix(".json.tmp")
        temp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)
        logger(f"[Streaming] Token salvo em {path}")
    import sounddevice as sd
    device = cfg.get("audio_loopback_device")
    if device is None: raise RuntimeError("Configure audio_loopback_device.")
    info = sd.query_devices(device)
    channels = max(1, min(2, int(info["max_output_channels"])))
    blocks = queue.Queue(maxsize=32)
    stopping = threading.Event()
    def callback(indata, frames, timing, status):
        if status: logger(f"[Streaming] {status}")
        try: blocks.put_nowait(bytes(indata))
        except queue.Full:
            try: blocks.get_nowait()
            except queue.Empty: pass
            try: blocks.put_nowait(bytes(indata))
            except queue.Full: pass
    stream = sd.InputStream(device=device, samplerate=48000, channels=channels,
        dtype="int16", blocksize=2048, extra_settings=_wasapi_loopback_settings(sd),
        callback=callback)
    stream.start()
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        def do_GET(self):
            if self.path != "/audio" or self.headers.get("Authorization") != "Bearer " + token:
                self.send_error(401); return
            self.send_response(200); self.send_header("Content-Type","application/octet-stream")
            self.send_header("X-Audio-Format",f"PCM;rate=48000;channels={channels};encoding=s16le")
            self.send_header("Transfer-Encoding","chunked"); self.end_headers()
            try:
                while not stopping.is_set():
                    try: data=blocks.get(timeout=1)
                    except queue.Empty: continue
                    self.wfile.write(f"{len(data):X}\r\n".encode()+data+b"\r\n"); self.wfile.flush()
            except (OSError, ConnectionError): pass
        def log_message(self, fmt, *args): logger("[Streaming] "+(fmt%args))
    server=ThreadingHTTPServer((cfg.get("audio_stream_host","0.0.0.0"),int(cfg.get("audio_stream_port",8765))),Handler)
    threading.Thread(target=server.serve_forever,daemon=True,name="jarvis-audio-servidor").start()
    logger(f"[Streaming] Ativo na porta {server.server_port} com token.")
    return server,stream,stopping


def _wasapi_output_device(sd, configured_device=None):
    """Escolhe uma saída WASAPI para capturar o áudio reproduzido no PC."""
    hostapis = sd.query_hostapis()
    wasapi_index = next(
        (index for index, api in enumerate(hostapis) if "wasapi" in str(api.get("name", "")).casefold()),
        None,
    )
    if wasapi_index is None:
        raise RuntimeError("Nenhum dispositivo de áudio Windows WASAPI foi encontrado.")

    if configured_device is not None:
        device = configured_device
    else:
        api = hostapis[wasapi_index]
        device = api.get("default_output_device", -1)
        if device is None or int(device) < 0:
            device = next(
                (
                    index for index in api.get("devices", [])
                    if int(sd.query_devices(index).get("max_output_channels", 0)) > 0
                ),
                None,
            )
        if device is None:
            raise RuntimeError("Não há uma saída de áudio WASAPI disponível.")

    info = sd.query_devices(device)
    api_index = int(info.get("hostapi", -1))
    api_name = str(hostapis[api_index].get("name", "")) if 0 <= api_index < len(hostapis) else ""
    if "wasapi" not in api_name.casefold():
        raise RuntimeError(
            f"O dispositivo configurado ({info.get('name', device)}) não usa WASAPI. "
            "Escolha uma saída WASAPI em audio_loopback_device."
        )
    if int(info.get("max_output_channels", 0)) < 1:
        raise RuntimeError(f"A saída de áudio não tem canais disponíveis: {info.get('name', device)}.")
    return device, info


def open_loopback(project_root: Path, publish, logger=print):
    """Captura a saída WASAPI e publica PCM apenas para clientes PWA autenticados."""
    config_path = project_root / "config" / "api_keys.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            config = {}
    except FileNotFoundError:
        config = {}
        logger("[Áudio do PC] Preferências ausentes; usando a saída WASAPI padrão.")
    except (OSError, ValueError) as exc:
        config = {}
        logger(f"[Áudio do PC] Não foi possível ler as preferências; usando padrões: {exc}")

    enabled = config.get("audio_stream_enabled", True)
    if enabled is False or str(enabled).strip().casefold() in {"0", "false", "no", "off"}:
        logger("[Áudio do PC] Transmissão desativada nas preferências.")
        return None

    import sounddevice as sd
    device, info = _wasapi_output_device(sd, config.get("audio_loopback_device"))
    channels = max(1, min(2, int(info["max_output_channels"])))

    def callback(indata, frames, timing, status):
        if status:
            logger(f"[Áudio do PC] {status}")
        try:
            publish(bytes(indata))
        except Exception as exc:
            logger(f"[Áudio do PC] Não foi possível enviar o bloco: {exc}")

    settings = _wasapi_loopback_settings(sd)
    kwargs = dict(
        device=device, samplerate=48000, channels=channels, dtype="int16",
        blocksize=2048, callback=callback,
    )
    if settings is not None:
        kwargs["extra_settings"] = settings
    try:
        stream = sd.InputStream(**kwargs)
        stream.start()
    except Exception as exc:
        logger(f"[Áudio do PC] Falha ao abrir loopback WASAPI: {exc}")
        # tenta sem extra_settings
        kwargs.pop("extra_settings", None)
        try:
            stream = sd.InputStream(**kwargs)
            stream.start()
        except Exception as exc2:
            logger(f"[Áudio do PC] Indisponível: {exc2}")
            return None
    logger(f"[Áudio do PC] Captura ativa: {info.get('name', device)}.")
    return stream
