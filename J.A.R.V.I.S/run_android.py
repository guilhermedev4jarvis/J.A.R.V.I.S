#!/usr/bin/env python3
"""J.A.R.V.I.S Android/Termux runtime.

This entry point intentionally does not import main.py, PyQt6, sounddevice,
PyAudio, pywin32, keyboard, mouse, pyautogui, pycaw, comtypes or winsdk.
It reuses the existing FastAPI dashboard and Google Gen AI SDK.
"""
from __future__ import annotations

import asyncio
import getpass
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
CONFIG_DIR = ROOT / "config"
KEY_FILE = CONFIG_DIR / "api_keys.json"

# Bind only to loopback. The mobile browser reaches the app through 127.0.0.1.
os.environ["JARVIS_BIND_HOST"] = "127.0.0.1"
os.environ.setdefault("JARVIS_TLS", "0")
os.environ.setdefault("JARVIS_ANDROID", "1")


def _read_config() -> dict[str, Any]:
    try:
        value = json.loads(KEY_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def _write_config(config: dict[str, Any]) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    temp = KEY_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, KEY_FILE)
    try:
        KEY_FILE.chmod(0o600)
    except OSError:
        pass


def _get_api_keys() -> tuple[str, str]:
    cfg = _read_config()
    key = str(cfg.get("gemini_api_key") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    live_key = str(
        os.environ.get("JARVIS_LIVE_API_KEY")
        or cfg.get("gemini_live_api_key")
        or (key if key and not key.startswith("AQ.") else "")
    ).strip()
    if not key:
        print("[JARVIS] Nenhuma chave Gemini encontrada em config/api_keys.json.")
        key = getpass.getpass("Cole sua chave Gemini/Vertex Express (entrada oculta): ").strip()
        if not key:
            raise RuntimeError("A chave da API Ã© obrigatÃ³ria para iniciar o chat.")
        cfg["gemini_api_key"] = key
        _write_config(cfg)
    return key, live_key


def _start_termux_audio() -> str:
    """Best-effort PulseAudio setup; the browser audio path remains the fallback."""
    if shutil.which("pulseaudio"):
        try:
            subprocess.run(
                ["pulseaudio", "--start", "--exit-idle-time=-1"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=6,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass

    sink = ""
    pactl = shutil.which("pactl")
    if pactl:
        try:
            result = subprocess.run(
                [pactl, "list", "short", "sinks"], capture_output=True,
                text=True, timeout=4, check=False,
            )
            names = [line.split()[1] for line in result.stdout.splitlines() if len(line.split()) >= 2]
            sink = next((name for name in names if name.lower() == "aaudio_sink"), "")
            if not sink and names:
                sink = names[0]
        except (OSError, subprocess.SubprocessError):
            pass

    if sink:
        os.environ["PULSE_SINK"] = sink
        print(f"[AUDIO] PulseAudio ativo; sink selecionado: {sink}")
    else:
        print("[AUDIO] Sink AAudio/PulseAudio nÃ£o detectado; usando o Ã¡udio do navegador Android.")

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            devices = subprocess.run(
                [ffmpeg, "-hide_banner", "-devices"], capture_output=True,
                text=True, timeout=5, check=False,
            )
            if "pulse" in (devices.stdout + devices.stderr).lower():
                print("[AUDIO] FFmpeg com saÃ­da PulseAudio disponÃ­vel (fallback opcional).")
            else:
                print("[AUDIO] FFmpeg instalado sem saÃ­da PulseAudio; o Ã¡udio do HUD continua disponÃ­vel.")
        except (OSError, subprocess.SubprocessError):
            pass
    else:
        print("[AUDIO] FFmpeg nÃ£o instalado; o Ã¡udio do HUD continua disponÃ­vel.")
    return sink


class FfmpegPulsePlayer:
    """Optional PCM output to a Termux PulseAudio sink (AAudio_sink when present)."""
    def __init__(self, sink: str):
        self.process = None
        self.lock = threading.Lock()
        ffmpeg = shutil.which("ffmpeg")
        if not sink or not ffmpeg:
            return
        try:
            devices = subprocess.run(
                [ffmpeg, "-hide_banner", "-devices"], capture_output=True,
                text=True, timeout=5, check=False,
            )
            if "pulse" not in (devices.stdout + devices.stderr).lower():
                print("[AUDIO] FFmpeg nÃ£o oferece saÃ­da PulseAudio; usando o navegador.")
                return
            self.process = subprocess.Popen(
                [ffmpeg, "-hide_banner", "-loglevel", "error",
                 "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "pipe:0",
                 "-f", "pulse", sink],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                bufsize=0,
            )
            print(f"[AUDIO] SaÃ­da local FFmpeg/PulseAudio ativa em {sink}.")
        except OSError as exc:
            self.process = None
            print(f"[AUDIO] FFmpeg/PulseAudio indisponÃ­vel ({exc}); usando saÃ­da no navegador.")

    def write(self, pcm: bytes) -> None:
        proc = self.process
        if proc is None or proc.poll() is not None or not proc.stdin:
            return
        try:
            with self.lock:
                proc.stdin.write(pcm)
        except (BrokenPipeError, OSError, ValueError):
            self.close()

    def close(self) -> None:
        proc, self.process = self.process, None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try: proc.kill()
            except Exception: pass


def _open_android_url(url: str) -> bool:
    """Open a URL without shell interpolation or ampersand corruption."""
    opener = shutil.which("termux-open-url")
    if opener:
        try:
            subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    am = shutil.which("am") or ("/system/bin/am" if Path("/system/bin/am").exists() else None)
    if am:
        try:
            subprocess.Popen(
                [am, "start", "-a", "android.intent.action.VIEW", "-d", url],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            return True
        except OSError:
            pass
    return False


def _wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.25)
    return False


class AndroidJarvis:
    def __init__(self, dashboard: Any, api_key: str, live_key: str, pulse_sink: str = ""):
        from core.gemini import client as create_gemini_client
        from google.genai import types as gtypes

        self.dashboard = dashboard
        self.api_key = api_key
        self.live_key = live_key
        self.gtypes = gtypes
        self.pulse_player = FfmpegPulsePlayer(pulse_sink)
        self.text_client = create_gemini_client(timeout_ms=60_000, key=api_key)
        self.text_model = "gemini-3.8-flash"
        self.history: list[dict[str, Any]] = []
        self.history_lock = threading.Lock()
        self.live_client = None
        self.live_session = None
        self.live_task: asyncio.Task | None = None
        self.live_ready = asyncio.Event()
        self.live_error = ""
        self._stop = asyncio.Event()

        dashboard._pc_audio_rate = 24000
        dashboard._pc_audio_channels = 1
        dashboard._pc_audio_available = bool(live_key and self.pulse_player.process is None)

        if live_key:
            # Gemini Live is a separate credential path. AQ.* Express Mode keys
            # cannot authenticate dedicated Live API models.
            from google import genai
            self.live_client = genai.Client(
                api_key=live_key,
                http_options=gtypes.HttpOptions(api_version="v1beta", timeout=60_000),
            )
        else:
            self.live_error = (
                "A chave AQ. do Vertex AI Express autentica o chat, mas nÃ£o o Gemini Live. "
                "Adicione gemini_live_api_key (chave Gemini Developer API) para habilitar voz ao vivo."
            )

    async def _broadcast_user(self, text: str) -> None:
        await self.dashboard.broadcast({
            "type": "log", "speaker": "user", "text": text,
            "ts": datetime.now().isoformat(),
        })

    async def _broadcast_reply(self, text: str) -> None:
        await self.dashboard.broadcast({"type": "reply", "text": text})

    def _generate_text_sync(self, prompt: str) -> str:
        system = (
            "VocÃª Ã© J.A.R.V.I.S., um assistente de IA executado em um celular Android 11 "
            "via Termux. Responda em portuguÃªs do Brasil por padrÃ£o, com clareza. "
            "VocÃª nÃ£o estÃ¡ no Windows nem em um PC: nÃ£o alegue controlar recursos que "
            "nÃ£o estejam disponÃ­veis no Android. Para comandos que exigem uma aÃ§Ã£o "
            "nativa, explique a limitaÃ§Ã£o em vez de afirmar que executou."
        )
        with self.history_lock:
            history = list(self.history[-12:])
        contents: list[dict[str, Any]] = [
            {"role": item["role"], "parts": [{"text": item["text"]}]}
            for item in history
        ]
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        last_error: Exception | None = None
        for model in (self.text_model, "gemini-2.5-flash-lite"):
            try:
                response = self.text_client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=self.gtypes.GenerateContentConfig(
                        system_instruction=system,
                        temperature=0.6,
                        max_output_tokens=1200,
                    ),
                )
                answer = (getattr(response, "text", None) or "").strip()
                if answer:
                    with self.history_lock:
                        self.history.extend([
                            {"role": "user", "text": prompt},
                            {"role": "model", "text": answer},
                        ])
                        self.history = self.history[-24:]
                    return answer
                last_error = RuntimeError("O Gemini retornou uma resposta vazia.")
            except Exception as exc:  # SDK/provider errors need to be shown in the HUD.
                last_error = exc
                message = str(exc).lower()
                if any(code in message for code in ("401", "403", "api key not valid", "permission_denied")):
                    break
        raise RuntimeError(f"Falha no Gemini: {last_error}")

    async def _handle_android_command(self, command: str) -> str | None:
        lowered = command.strip().casefold()
        if lowered in {"ajuda android", "/ajuda", "comandos android"}:
            return (
                "Comandos locais disponÃ­veis: /status, /hora, /bateria e /abrir https://site. "
                "Outras mensagens sÃ£o enviadas ao Gemini."
            )
        if lowered in {"/hora", "que horas sÃ£o", "horas"}:
            return datetime.now().astimezone().strftime("Agora sÃ£o %H:%M:%S de %d/%m/%Y.")
        if lowered in {"/status", "status android"}:
            return f"J.A.R.V.I.S. ativo no Android/Termux. Python {sys.version.split()[0]}."
        if lowered in {"/bateria", "bateria"}:
            tool = shutil.which("termux-battery-status")
            if not tool:
                return "Instale o pacote Termux:API e o aplicativo Termux:API para consultar a bateria."
            try:
                proc = await asyncio.create_subprocess_exec(
                    tool, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                out, _ = await asyncio.wait_for(proc.communicate(), timeout=8)
                data = json.loads(out.decode("utf-8", "replace"))
                return f"Bateria: {data.get('percentage', '?')}%; estado: {data.get('status', 'indisponÃ­vel')}."
            except Exception as exc:
                return f"NÃ£o consegui consultar a bateria: {exc}"
        if lowered.startswith("/abrir "):
            url = command.split(None, 1)[1].strip()
            if not url.startswith(("https://", "http://")):
                return "Por seguranÃ§a, use um endereÃ§o que comece com https:// ou http://."
            if _open_android_url(url):
                return "Solicitei ao Android que abrisse o endereÃ§o no navegador."
            return "NÃ£o encontrei termux-open-url nem o comando am para abrir o endereÃ§o."
        return None

    async def command_worker(self) -> None:
        while not self._stop.is_set():
            try:
                command = await asyncio.wait_for(self.dashboard._command_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if not isinstance(command, str) or not command.strip():
                continue
            command = command.strip()
            await self._broadcast_user(command)
            try:
                local_answer = await self._handle_android_command(command)
                if local_answer is not None:
                    await self._broadcast_reply(local_answer)
                    continue
                if self.live_session is not None and self.live_ready.is_set():
                    await self.live_session.send_client_content(
                        turns={"role": "user", "parts": [{"text": command}]},
                        turn_complete=True,
                    )
                else:
                    answer = await asyncio.to_thread(self._generate_text_sync, command)
                    await self._broadcast_reply(answer)
            except Exception as exc:
                await self._broadcast_reply(str(exc)[:1800])

    async def _send_phone_audio(self, session: Any) -> None:
        """Forward 16 kHz mono PCM chunks received from the mobile browser."""
        while not self._stop.is_set():
            try:
                item = await asyncio.wait_for(self.dashboard._phone_audio_queue.get(), timeout=0.5)
            except asyncio.TimeoutError:
                continue
            if not isinstance(item, dict):
                continue
            data = item.get("data")
            if not isinstance(data, (bytes, bytearray)) or not data:
                continue
            await session.send_realtime_input(
                audio=self.gtypes.Blob(data=bytes(data), mime_type="audio/pcm;rate=16000")
            )

    async def _receive_live(self, session: Any) -> None:
        async for message in session.receive():
            server_content = getattr(message, "server_content", None)
            if not server_content:
                continue
            input_tx = getattr(server_content, "input_transcription", None)
            input_text = getattr(input_tx, "text", None) if input_tx else None
            if input_text:
                await self.dashboard.broadcast({
                    "type": "log", "speaker": "user", "text": input_text,
                    "ts": datetime.now().isoformat(),
                })
            output_tx = getattr(server_content, "output_transcription", None)
            output_text = getattr(output_tx, "text", None) if output_tx else None
            if output_text:
                await self._broadcast_reply(output_text)
            model_turn = getattr(server_content, "model_turn", None)
            for part in (getattr(model_turn, "parts", None) or []):
                text = getattr(part, "text", None)
                if text and not output_text:
                    await self._broadcast_reply(text)
                inline = getattr(part, "inline_data", None)
                if inline is not None:
                    audio = getattr(inline, "data", None)
                    if isinstance(audio, (bytes, bytearray)) and audio:
                        if self.pulse_player.process is not None:
                            self.pulse_player.write(bytes(audio))
                        else:
                            self.dashboard.send_pc_audio(bytes(audio))

    async def live_worker(self) -> None:
        if self.live_client is None:
            print("[LIVE] Desativado: " + self.live_error)
            return
        model = os.environ.get("JARVIS_LIVE_MODEL", "gemini-3.1-flash-live-preview")
        config = self.gtypes.LiveConnectConfig(
            response_modalities=[self.gtypes.Modality.AUDIO],
            input_audio_transcription=self.gtypes.AudioTranscriptionConfig(),
            output_audio_transcription=self.gtypes.AudioTranscriptionConfig(),
            system_instruction=(
                "VocÃª Ã© J.A.R.V.I.S. Fale em portuguÃªs do Brasil. Seja objetivo, "
                "natural e Ãºtil. VocÃª estÃ¡ conversando com o usuÃ¡rio pelo celular Android."
            ),
        )
        while not self._stop.is_set():
            try:
                print(f"[LIVE] Conectando ao modelo {model}...")
                async with self.live_client.aio.live.connect(model=model, config=config) as session:
                    self.live_session = session
                    self.live_ready.set()
                    self.dashboard._pc_audio_available = self.pulse_player.process is None
                    await self.dashboard.broadcast({
                        "type": "sys", "text": "Gemini Live conectado. Ative o microfone no HUD para conversar por voz."
                    })
                    print("[LIVE] SessÃ£o de voz conectada.")
                    sender = asyncio.create_task(self._send_phone_audio(session))
                    receiver = asyncio.create_task(self._receive_live(session))
                    done, pending = await asyncio.wait(
                        (sender, receiver), return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    for task in done:
                        error = task.exception()
                        if error:
                            raise error
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.live_ready.clear()
                self.live_session = None
                self.dashboard._pc_audio_available = False
                print(f"[LIVE] IndisponÃ­vel: {exc}")
                await self.dashboard.broadcast({
                    "type": "sys", "text": f"Gemini Live desconectado: {str(exc)[:350]}. O chat de texto continua ativo."
                })
                await asyncio.sleep(5)
            finally:
                self.live_ready.clear()
                self.live_session = None

    async def run(self) -> None:
        worker = asyncio.create_task(self.command_worker(), name="jarvis-android-commands")
        live = asyncio.create_task(self.live_worker(), name="jarvis-android-live")
        try:
            await asyncio.gather(worker, live)
        finally:
            self._stop.set()
            worker.cancel()
            live.cancel()
            await asyncio.gather(worker, live, return_exceptions=True)


async def _main() -> None:
    try:
        import fastapi  # noqa: F401
        import uvicorn  # noqa: F401
        import cryptography  # noqa: F401
        from dashboard.server import DashboardServer
    except Exception as exc:
        raise RuntimeError(
            "DependÃªncias Android ausentes. Execute: pip install -r android/requirements-termux.txt"
        ) from exc

    from fastapi import Request
    from fastapi.responses import JSONResponse

    api_key, live_key = _get_api_keys()
    if api_key.startswith("AQ.") and not live_key:
        print("[GEMINI] Chave Vertex Express AQ. detectada: chat de texto habilitado; Live requer chave separada.")
    elif live_key:
        print("[GEMINI] Chave de Live configurada; tentativa de conexÃ£o WebSocket ativada.")

    pulse_sink = _start_termux_audio()
    dashboard = DashboardServer()
    pin = os.environ.get("JARVIS_APP_PASSWORD", "").strip()
    if not pin:
        pin = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        os.environ["JARVIS_APP_PASSWORD"] = pin
        dashboard._pwa_master_password = pin
    else:
        dashboard._pwa_master_password = pin

    # The query token is a random local session token; it is not the API key.
    session_token = secrets.token_urlsafe(32)
    session_secret = secrets.token_urlsafe(24)
    dashboard._tokens.add(session_token)
    dashboard._token_keys[session_token] = session_secret
    dashboard._aes_key(session_secret)

    runtime = AndroidJarvis(dashboard, api_key, live_key, pulse_sink=pulse_sink)

    async def android_live_status(request: Request):
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not bearer or bearer not in dashboard._tokens:
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        return JSONResponse({
            "live_available": runtime.live_client is not None,
            "live_reason": runtime.live_error if runtime.live_client is None else "",
            "audio_output": "ffmpeg-pulseaudio" if runtime.pulse_player.process is not None else "browser-web-audio",
        })

    dashboard.app.add_api_route("/api/android-live-status", android_live_status, methods=["GET"])
    server_task = asyncio.create_task(dashboard.serve(), name="jarvis-android-dashboard")
    try:
        ready = await asyncio.to_thread(_wait_for_port, "127.0.0.1", 8000, 25.0)
        if not ready:
            raise RuntimeError("O servidor HTTPS nÃ£o abriu a porta 8000. Verifique config/certs/ e as dependÃªncias.")
        local_url = f"http://127.0.0.1:8000/?token={session_token}"
        print("\n" + "=" * 60)
        print("J.A.R.V.I.S. ANDROID / TERMUX")
        print("Dashboard: " + local_url)
        print("PIN de acesso alternativo: " + pin)
        print("Chave de API: configurada (oculta)")
        print("Chat: ativo | Gemini Live: " + ("configurado" if live_key else "aguardando chave Live separada"))
        print("Para microfone: abra o HUD por HTTPS e toque em CONVERSAR POR VOZ.")
        print("Pressione CTRL+C para encerrar.")
        print("=" * 60 + "\n")
        if not _open_android_url(local_url):
            print("[ANDROID] NÃ£o consegui abrir o navegador automaticamente. Copie o endereÃ§o acima.")
        await runtime.run()
    finally:
        await dashboard.stop()
        runtime.pulse_player.close()
        server_task.cancel()
        await asyncio.gather(server_task, return_exceptions=True)


def main() -> int:
    try:
        asyncio.run(_main())
        return 0
    except KeyboardInterrupt:
        print("\n[JARVIS] Encerrado pelo usuÃ¡rio.")
        return 0
    except Exception as exc:
        print(f"\n[JARVIS] Falha ao iniciar Android: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

