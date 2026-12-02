"""FastAPI PWA remota conectada à sessão ativa de ``main.app.JarvisLive``.

Não cria um segundo LLM: chat, STT, ações e TTS usam o mesmo session engine
que o aplicativo desktop já abriu. O transporte de voz usa PCM16 mono 16 kHz
na entrada e PCM16 mono 24 kHz na saída (Gemini Live / contrato do runtime).
"""
from __future__ import annotations

import asyncio
import base64
import os
import time
from contextlib import asynccontextmanager
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import bridge
from .security import ensure_access_token, token_matches

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
MAX_AUDIO_BYTES = 16 * 1024 * 1024


class LoginBody(BaseModel):
    token: str = Field(min_length=32, max_length=512)


class ChatBody(BaseModel):
    text: str = Field(min_length=1, max_length=8000)


class VisionBody(BaseModel):
    source: str = Field(default="screen", pattern="^(screen|webcam)$")
    analyze: bool = False
    question: str = Field(default="Descreva o que aparece nesta imagem.", max_length=1000)


class AudioBody(BaseModel):
    sample_rate: int = 16000


class ConfirmBody(BaseModel):
    approved: bool


class LoginLimiter:
    def __init__(self, limit: int = 8, window: float = 60.0):
        self.limit = limit
        self.window = window
        self.hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True


def _state_snapshot(runtime: Any) -> dict:
    state = "offline"
    speaking = False
    session_ready = False
    if runtime is not None:
        try:
            raw = str(getattr(getattr(runtime, "ui", None), "state", "IDLE")).upper()
            speaking = bool(getattr(runtime, "_is_speaking", False))
            session_ready = getattr(runtime, "session", None) is not None
            if speaking or raw == "SPEAKING":
                state = "speaking"
            elif raw in ("THINKING", "PROCESSING"):
                state = "thinking"
            elif raw in ("LISTENING", "ACTIVE"):
                state = "listening"
            elif session_ready:
                state = "idle"
            else:
                state = "starting"
        except Exception:
            state = "unknown"
    cpu = ram = None
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=None)
        ram = psutil.virtual_memory().percent
    except Exception:
        pass
    return {
        "type": "telemetry", "state": state, "cpu_percent": cpu,
        "ram_percent": ram, "session_ready": session_ready,
        "speaking": speaking, "connected_clients": bridge.client_count(),
        "ts": time.time(),
    }


def _mission_snapshot() -> list[dict]:
    try:
        from actions.ai_core.swarm_executor import list_missions
        return list_missions()
    except Exception:
        return []


def _security_events(limit: int = 30) -> list[dict]:
    try:
        from core.event_bus import recent_events
        events = recent_events(max(1, min(100, limit)))
        return [e for e in events if str(e.get("event", "")).startswith(("security.", "vision."))][-limit:]
    except Exception:
        return []


def _capture(source: str) -> tuple[bytes, str]:
    from actions.desktop.live_vision import capture_snapshot
    return capture_snapshot(source)


def create_app(runtime: Any = None) -> FastAPI:
    token, generated, token_file = ensure_access_token(ROOT)
    if generated:
        print("\n" + "=" * 72, flush=True)
        print("[J.A.R.V.I.S. REMOTO] Token de acesso gerado e salvo localmente:", flush=True)
        print(token, flush=True)
        print("Copie-o para a tela de login da PWA. NÃO compartilhe nem publique este token.", flush=True)
        print("Arquivo:", str(token_file), flush=True)
        print("=" * 72 + "\n", flush=True)
    else:
        print("[J.A.R.V.I.S. REMOTO] Token já configurado (não será impresso por segurança).", flush=True)

    if runtime is not None:
        bridge.register_runtime(runtime)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        # The bridge also works in standalone/TestClient mode, not only when
        # start_embedded() attaches it to the already-running JarvisLive loop.
        current = application.state.runtime or bridge.get_runtime()
        if current is not None:
            bridge.register_runtime(current, asyncio.get_running_loop())
        yield

    app = FastAPI(title="J.A.R.V.I.S. Remote", version="1.0.0", docs_url=None,
                  redoc_url=None, lifespan=lifespan)
    app.state.access_token = token
    app.state.login_limiter = LoginLimiter()
    app.state.runtime = runtime
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(self)")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
            "style-src 'self'; script-src 'self'; connect-src 'self' ws: wss:; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'",
        )
        return response

    async def auth(request: Request, authorization: str | None = Header(default=None)) -> None:
        candidate = (authorization or "").removeprefix("Bearer ").strip()
        if not token_matches(candidate, app.state.access_token):
            raise HTTPException(status_code=401, detail="Token inválido ou ausente.")

    def get_runtime():
        current = app.state.runtime or bridge.get_runtime()
        if current is None:
            raise HTTPException(status_code=503, detail="J.A.R.V.I.S. ainda não registrou o runtime.")
        return current

    @app.get("/", include_in_schema=False)
    async def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/manifest.json", include_in_schema=False)
    async def manifest():
        return FileResponse(STATIC / "manifest.json", media_type="application/manifest+json")

    @app.get("/service-worker.js", include_in_schema=False)
    async def service_worker():
        return FileResponse(STATIC / "service-worker.js", media_type="application/javascript",
                            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

    @app.post("/api/login")
    async def login(body: LoginBody, request: Request):
        host = request.client.host if request.client else "unknown"
        if not app.state.login_limiter.allow(host):
            raise HTTPException(status_code=429, detail="Muitas tentativas. Aguarde um minuto.")
        if not token_matches(body.token, app.state.access_token):
            raise HTTPException(status_code=401, detail="Token incorreto.")
        return {"ok": True, "authenticated": True}

    @app.get("/api/health")
    async def health():
        return {"ok": True, "runtime_attached": bridge.get_runtime() is not None,
                "token_configured": bool(app.state.access_token)}

    @app.get("/api/telemetry")
    async def telemetry(_=Depends(auth)):
        base = _state_snapshot(get_runtime())
        try:
            from actions.system.hw_telemetry import collect
            hw = collect()
            base["hardware"] = hw
            base["cpu_percent"] = (hw.get("cpu") or {}).get("percent", base.get("cpu_percent"))
            base["ram_percent"] = (hw.get("memory") or {}).get("ram_percent", base.get("ram_percent"))
            base["gpu"] = hw.get("gpu") or {}
            base["datacenter"] = hw.get("datacenter") or {}
            base["cpu_temp"] = (hw.get("cpu") or {}).get("temp_c")
        except Exception as exc:
            base["hardware_error"] = type(exc).__name__
        try:
            from core.control_center import load
            base["operation_mode"] = load().get("operation_mode", "offline")
            base["llm_model"] = load().get("llm_model", "jarvis-os-coder")
        except Exception:
            import os
            base["operation_mode"] = "offline" if os.getenv("JARVIS_OFFLINE", "1") == "1" else "online"
        return base

    @app.get("/api/control-center")
    async def get_control_center(_=Depends(auth)):
        try:
            from core.control_center import load
            return {"ok": True, "config": load()}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    class ControlCenterBody(BaseModel):
        updates: dict = Field(default_factory=dict)
        operation_mode: str | None = None
        gemini_api_key: str | None = None

    @app.post("/api/control-center")
    async def post_control_center(body: ControlCenterBody, _=Depends(auth)):
        try:
            from core.control_center import load, save, set_operation_mode
            cfg = load()
            if body.updates:
                cfg = save(body.updates)
            if body.operation_mode:
                from actions.ai_core.switch_operation_mode import handler as sw
                result = sw(parameters={
                    "action": body.operation_mode,
                    "gemini_api_key": body.gemini_api_key or "",
                })
                cfg = load()
                return {"ok": True, "config": cfg, "switch": str(result)}
            return {"ok": True, "config": cfg}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}")

    class GameModeBody(BaseModel):
        action: str = Field(default="game_mode")
        app: str = Field(default="")

    @app.post("/api/system/game-mode")
    async def game_mode(body: GameModeBody, _=Depends(auth)):
        try:
            from actions.system.windows_os_shell import handler as gm
            result = gm(parameters={"action": body.action, "app": body.app})
            return {"ok": True, "result": str(result)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    
    @app.get("/api/storage/analyze")
    async def storage_analyze(path: str = "C:\\", _=Depends(auth)):
        try:
            from actions.system.disk_space_analyzer import handler as ha
            result = ha(parameters={"action": "analyze", "path": path})
            return {"ok": True, "result": result}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.get("/api/house-map")
    async def house_map_get(_=Depends(auth)):
        try:
            from core.house_map import get_manager
            return {"ok": True, "summary": get_manager().get_house_summary()}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    class HouseRoomBody(BaseModel):
        key: str
        nome_exibicao: str | None = None
        largura_m: float = 0
        comprimento_m: float = 0
        pe_direito_m: float = 2.8
        andar: int = 1
        conectado_com: list[str] = Field(default_factory=list)
        notas: str = ""

    @app.post("/api/house-map/room")
    async def house_map_room(body: HouseRoomBody, _=Depends(auth)):
        try:
            from core.house_map import get_manager
            room = get_manager().register_room(
                body.key,
                nome_exibicao=body.nome_exibicao,
                largura_m=body.largura_m,
                comprimento_m=body.comprimento_m,
                pe_direito_m=body.pe_direito_m,
                andar=body.andar,
                conectado_com=body.conectado_com,
                notas=body.notas,
            )
            return {"ok": True, "room": room}
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))

    @app.get("/api/house-map/image/{filename}")
    async def house_map_image(filename: str, _=Depends(auth)):
        try:
            from core.paths import get_house_map_dir
            fp = get_house_map_dir() / Path(filename).name
            if not fp.is_file():
                raise HTTPException(status_code=404, detail="not found")
            return FileResponse(fp)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=500, detail=str(exc))


    @app.post("/api/chat")
    async def chat(body: ChatBody, _=Depends(auth)):
        runtime_obj = get_runtime()
        try:
            await runtime_obj.remote_send_text(body.text)
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Falha ao enviar ao runtime: {type(exc).__name__}")
        return {"ok": True, "queued": True}

    @app.post("/api/audio")
    async def audio(request: Request, sample_rate: int = 16000,
                    _=Depends(auth)):
        if sample_rate != 16000:
            raise HTTPException(status_code=415, detail="Envie PCM16 mono a 16000 Hz.")
        data = await request.body()
        if not data or len(data) > MAX_AUDIO_BYTES or len(data) % 2:
            raise HTTPException(status_code=400, detail="Áudio PCM inválido ou acima do limite.")
        runtime_obj = get_runtime()
        try:
            runtime_obj.remote_audio_start()
            for offset in range(0, len(data), 3200):
                await runtime_obj.remote_push_audio(data[offset:offset + 3200])
            await runtime_obj.remote_audio_end()
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Falha no áudio: {type(exc).__name__}")
        return {"ok": True, "bytes_received": len(data), "sample_rate": sample_rate}

    @app.post("/api/vision")
    async def vision(body: VisionBody, _=Depends(auth)):
        runtime_obj = get_runtime()
        try:
            image_bytes, mime = await asyncio.to_thread(_capture, body.source)
            try:
                from core.event_bus import publish
                publish("vision.remote_snapshot", source=body.source, mime_type=mime,
                        size_bytes=len(image_bytes), origin="pwa")
            except Exception:
                pass
            if body.analyze:
                await runtime_obj.remote_send_image(image_bytes, mime, body.question)
            return {"ok": True, "source": body.source, "mime_type": mime,
                    "image_base64": base64.b64encode(image_bytes).decode("ascii"),
                    "analysis_sent": bool(body.analyze)}
        except Exception as exc:
            raise HTTPException(status_code=503, detail=f"Captura indisponível: {type(exc).__name__}: {str(exc)[:160]}")

    @app.get("/api/missions")
    async def missions(_=Depends(auth)):
        return {"missions": _mission_snapshot()}

    @app.get("/api/security/events")
    async def security_events(limit: int = 30, _=Depends(auth)):
        return {"events": _security_events(limit)}

    @app.post("/api/confirmation/{confirmation_id}")
    async def approve(confirmation_id: str, body: ConfirmBody,
                      _=Depends(auth)):
        ok = bridge.resolve_remote_confirmation(confirmation_id, body.approved)
        if not ok:
            raise HTTPException(status_code=409, detail="Solicitação expirada ou já respondida.")
        return {"ok": True, "approved": body.approved}

    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        await websocket.accept()
        try:
            first = await asyncio.wait_for(websocket.receive_json(), timeout=6.0)
        except Exception:
            await websocket.close(code=4401, reason="Autenticação necessária")
            return
        if not isinstance(first, dict) or first.get("type") != "auth" or not token_matches(
                str(first.get("token") or ""), app.state.access_token):
            await websocket.close(code=4401, reason="Token inválido")
            return

        runtime_obj = app.state.runtime or bridge.get_runtime()
        if runtime_obj is None:
            await websocket.send_json({"type": "error", "message": "Runtime ainda não está pronto."})
        outgoing = await bridge.add_client(websocket)
        await websocket.send_json({"type": "auth_ok", "sample_rate_in": 16000, "sample_rate_out": 24000})

        async def writer():
            while True:
                event = await outgoing.get()
                await websocket.send_json(event)

        writer_task = asyncio.create_task(writer(), name="jarvis-pwa-ws-writer")
        try:
            while True:
                try:
                    packet = await asyncio.wait_for(websocket.receive(), timeout=1.0)
                except asyncio.TimeoutError:
                    try:
                        outgoing.put_nowait(_state_snapshot(runtime_obj))
                    except asyncio.QueueFull:
                        pass
                    continue
                if packet.get("type") == "websocket.disconnect":
                    break
                binary = packet.get("bytes")
                if binary is not None:
                    if len(binary) > 128_000 or len(binary) % 2:
                        await websocket.send_json({"type": "error", "message": "Bloco PCM inválido."})
                        continue
                    if runtime_obj is not None:
                        await runtime_obj.remote_push_audio(binary)
                    continue
                raw = packet.get("text")
                if not raw:
                    continue
                import json
                try:
                    msg = json.loads(raw)
                except ValueError:
                    await websocket.send_json({"type": "error", "message": "JSON inválido."})
                    continue
                kind = str(msg.get("type") or "")
                if kind == "chat":
                    text = str(msg.get("text") or "").strip()
                    if not text or len(text) > 8000:
                        continue
                    await runtime_obj.remote_send_text(text)
                    bridge.publish({"type": "user_message", "text": text[:1000]})
                elif kind == "audio_start":
                    if runtime_obj is not None:
                        runtime_obj.remote_audio_start()
                elif kind == "audio_end":
                    if runtime_obj is not None:
                        await runtime_obj.remote_audio_end()
                elif kind == "interrupt":
                    if runtime_obj is not None:
                        runtime_obj.interrupt()
                elif kind == "vision":
                    source = "webcam" if msg.get("source") == "webcam" else "screen"
                    try:
                        image_bytes, mime = await asyncio.to_thread(_capture, source)
                        await websocket.send_json({"type": "vision_image", "source": source,
                            "mime_type": mime, "image_base64": base64.b64encode(image_bytes).decode("ascii")})
                    except Exception as exc:
                        await websocket.send_json({"type": "error", "message": f"Visão indisponível: {type(exc).__name__}"})
                elif kind == "ping":
                    await websocket.send_json({"type": "pong", "ts": time.time()})
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            try:
                await websocket.send_json({"type": "error", "message": f"Conexão encerrada: {type(exc).__name__}"})
            except Exception:
                pass
        finally:
            writer_task.cancel()
            bridge.remove_client(websocket)
            if runtime_obj is not None:
                try:
                    runtime_obj.remote_audio_stop()
                except Exception:
                    pass

    return app


async def start_embedded(runtime: Any) -> asyncio.Task | None:
    """Start the PWA server inside the already-running J.A.R.V.I.S. event loop."""
    enabled = os.getenv("JARVIS_REMOTE_ENABLED", "true").strip().lower() not in {"0", "false", "no", "off"}
    if not enabled:
        print("[REMOTE] Servidor PWA desativado por JARVIS_REMOTE_ENABLED.", flush=True)
        return None
    try:
        import uvicorn
        host = os.getenv("JARVIS_REMOTE_HOST", "127.0.0.1").strip() or "127.0.0.1"
        port = int(os.getenv("JARVIS_REMOTE_PORT", "8765"))
        if not 1 <= port <= 65535:
            raise ValueError("JARVIS_REMOTE_PORT fora do intervalo válido")
        app.state.runtime = runtime
        bridge.register_runtime(runtime, asyncio.get_running_loop())
        config = uvicorn.Config(app, host=host, port=port, log_level="warning",
                                access_log=False, lifespan="off")
        server = uvicorn.Server(config)
        task = asyncio.create_task(server.serve(), name="jarvis-pwa-server")
        runtime._remote_uvicorn = server
        runtime._remote_server_task = task
        await asyncio.sleep(0.15)
        print(f"[REMOTE] PWA disponível em http://{host}:{port} (use HTTPS/VPN para acessar pelo celular).", flush=True)
        if host in {"0.0.0.0", "::"}:
            print("[REMOTE] AVISO: servidor exposto na rede. Use túnel privado HTTPS; não faça port-forward público.", flush=True)
        return task
    except Exception as exc:
        print(f"[REMOTE] Servidor PWA não iniciou: {type(exc).__name__}: {exc}", flush=True)
        return None


app = create_app()


# --- Protocolo Segunda Tela / abilities / brain ---
try:
    @app.get("/api/abilities")
    def api_abilities():
        from core.self_inspector import read_abilities
        return read_abilities()

    @app.get("/api/brain/stats")
    def api_brain_stats():
        from native_brain.bridge import get_brain
        return get_brain().stats()

    @app.get("/api/brain/routine")
    def api_brain_routine():
        from native_brain.bridge import get_brain
        msg, prior = get_brain().routine()
        return {"suggestion": msg, "prior": prior}

    @app.get("/api/protocols")
    def api_protocols():
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[1] / "config" / "protocolos.json"
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        return {}

    @app.post("/api/drop")
    def api_drop(payload: dict):
        """Drop rápido: texto para clipboard do PC (best-effort)."""
        text = str((payload or {}).get("text") or "")
        try:
            import subprocess, sys
            if sys.platform.startswith("win"):
                subprocess.run(["cmd", "/c", "echo " + text + "| clip"], shell=False, timeout=5)
            return {"ok": True, "bytes": len(text)}
        except Exception as e:
            return {"ok": False, "error": type(e).__name__}
except Exception as _route_err:
    print("[server] ability routes skip:", _route_err)
