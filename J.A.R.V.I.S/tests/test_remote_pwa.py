"""Regressão da PWA remota; não precisa de Gemini, câmera ou microfone reais."""
from __future__ import annotations

import asyncio
import base64
import os

import pytest

# Prevent collection from creating a real local token in the source checkout.
_TEST_TOKEN = "jarvis-remote-test-token-" + ("x" * 40)
os.environ["JARVIS_ACCESS_TOKEN"] = _TEST_TOKEN

from fastapi.testclient import TestClient

from server.app import create_app
from server import bridge


class FakeRuntime:
    def __init__(self):
        self.ui = type("UI", (), {"state": "LISTENING"})()
        self.session = object()
        self._is_speaking = False
        self.texts: list[str] = []
        self.audio = bytearray()
        self.audio_started = False
        self.audio_ended = False
        self.audio_stopped = False
        self.interrupted = False
        self.images = []

    async def remote_send_text(self, text: str):
        self.texts.append(text)
        bridge.publish({"type": "remote_command_accepted", "text": text[:1000]})

    def remote_audio_start(self):
        self.audio_started = True

    async def remote_push_audio(self, data: bytes):
        self.audio.extend(data)

    async def remote_audio_end(self):
        self.audio_ended = True

    def remote_audio_stop(self):
        self.audio_stopped = True

    def interrupt(self):
        self.interrupted = True

    async def remote_send_image(self, image: bytes, mime: str, question: str):
        self.images.append((image, mime, question))


def _client():
    runtime = FakeRuntime()
    return runtime, TestClient(create_app(runtime))


def test_http_auth_chat_audio_and_telemetry(monkeypatch):
    runtime, client = _client()
    with client:
        assert client.get("/api/telemetry").status_code == 401
        headers = {"Authorization": f"Bearer {_TEST_TOKEN}"}
        response = client.get("/api/telemetry", headers=headers)
        assert response.status_code == 200
        assert response.json()["session_ready"] is True

        response = client.post("/api/chat", headers=headers, json={"text": "Olá do celular"})
        assert response.status_code == 200
        assert runtime.texts == ["Olá do celular"]

        pcm = b"\x00\x00" * 800
        response = client.post("/api/audio?sample_rate=16000", headers=headers, content=pcm)
        assert response.status_code == 200
        assert bytes(runtime.audio) == pcm
        assert runtime.audio_started and runtime.audio_ended


def test_websocket_auth_chat_audio_and_interrupt():
    runtime, client = _client()
    with client:
        with client.websocket_connect("/ws") as ws:
            ws.send_json({"type": "auth", "token": _TEST_TOKEN})
            assert ws.receive_json()["type"] == "auth_ok"

            ws.send_json({"type": "chat", "text": "Mensagem pelo WS"})
            event = ws.receive_json()
            assert event["type"] == "remote_command_accepted"
            assert runtime.texts == ["Mensagem pelo WS"]

            ws.send_json({"type": "audio_start"})
            pcm = b"\x01\x00" * 100
            ws.send_bytes(pcm)
            ws.send_json({"type": "audio_end"})
            ws.send_json({"type": "interrupt"})
            # A binary frame is consumed before the next JSON command.
            # Give the ASGI app a moment to process all queued packets.
            import time
            time.sleep(0.05)
            assert runtime.audio_started
            assert bytes(runtime.audio) == pcm
            assert runtime.audio_ended
            assert runtime.interrupted


def test_vision_endpoint_is_explicit_and_returns_snapshot(monkeypatch):
    import server.app as remote_app
    monkeypatch.setattr(remote_app, "_capture", lambda source: (b"fake-png", "image/png"))
    runtime, client = _client()
    with client:
        response = client.post(
            "/api/vision",
            headers={"Authorization": f"Bearer {_TEST_TOKEN}"},
            json={"source": "screen", "analyze": True, "question": "O que há na tela?"},
        )
        assert response.status_code == 200
        body = response.json()
        assert base64.b64decode(body["image_base64"]) == b"fake-png"
        assert body["analysis_sent"] is True
        assert runtime.images[0][2] == "O que há na tela?"


def test_env_env_token_and_remote_settings(tmp_path, monkeypatch):
    from server.security import ensure_access_token

    for name in (
        "JARVIS_ACCESS_TOKEN", "JARVIS_REMOTE_ENABLED", "JARVIS_REMOTE_HOST",
        "JARVIS_REMOTE_PORT", "JARVIS_WAKEWORD_MODEL_PATH",
    ):
        monkeypatch.delenv(name, raising=False)
    token = "z" * 48
    (tmp_path / ".env.env").write_text(
        f"JARVIS_ACCESS_TOKEN={token}\nJARVIS_REMOTE_HOST=0.0.0.0\nJARVIS_REMOTE_PORT=8765\n",
        encoding="utf-8",
    )
    got, generated, source = ensure_access_token(tmp_path)
    assert got == token and not generated and source.name == ".env.env"
    assert os.environ["JARVIS_REMOTE_HOST"] == "0.0.0.0"
    assert os.environ["JARVIS_REMOTE_PORT"] == "8765"


def test_remote_confirmation_resolves_exact_pending_id():
    from core import confirm
    from server.confirmation import run_action_with_approval

    async def scenario():
        ui = type("UI", (), {
            "show_confirm": lambda self, title, detail: None,
            "hide_confirm": lambda self: None,
            "write_log": lambda self, message: None,
        })()
        bridge.register_runtime(object(), asyncio.get_running_loop())
        bridge.install_confirmation_bridge(ui)
        task = asyncio.create_task(run_action_with_approval(
            object(), "test_sensitive_action", {"value": 1}, lambda: "approved-result", timeout=2,
        ))
        for _ in range(100):
            current = bridge.current_confirmation()
            if current:
                break
            await asyncio.sleep(0.01)
        assert current is not None
        assert not bridge.resolve_remote_confirmation("wrong-id", True)
        assert bridge.resolve_remote_confirmation(current["id"], True)
        assert await task == "approved-result"

    asyncio.run(scenario())


def test_optional_local_speaker_profile_round_trip(tmp_path, monkeypatch):
    import numpy as np
    import voice.wake_and_auth as voice_auth

    monkeypatch.setattr(voice_auth, "PROFILE", tmp_path / "speaker.json")
    voice_auth.clear_recent_audio()
    rate = voice_auth.SAMPLE_RATE
    t = np.arange(rate * 3, dtype=np.float32) / rate
    signal = (0.18 * np.sin(2 * np.pi * 180 * t) +
              0.07 * np.sin(2 * np.pi * 420 * t))
    pcm = (signal * 32767).astype(np.int16).tobytes()
    voice_auth.enroll_speaker(pcm, label="test-owner")
    voice_auth.record_recent_audio(pcm)
    result = voice_auth.verify_recent_speaker(min_seconds=1.0)
    assert result.accepted is True
    assert result.score > 0.99
    voice_auth.clear_recent_audio()
