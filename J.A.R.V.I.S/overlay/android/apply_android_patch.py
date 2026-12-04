#!/usr/bin/env python3
"""Patch the existing J.A.R.V.I.S. checkout for the Termux entry point.

Safe to run more than once. Original files are backed up once as *.pre-android.
"""
from __future__ import annotations
import re
import shutil
import sys
from pathlib import Path


def replace_once(path: Path, old: str, new: str, label: str) -> None:
    text = path.read_text(encoding="utf-8")
    if new in text:
        print(f"[patch] OK (já aplicado): {label}")
        return
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: esperado 1 trecho, encontrado {count} em {path}")
    backup = path.with_name(path.name + ".pre-android")
    if not backup.exists():
        shutil.copy2(path, backup)
    path.write_text(text.replace(old, new, 1), encoding="utf-8")
    print(f"[patch] Aplicado: {label}")


def patch_gemini(root: Path) -> None:
    path = root / "core" / "gemini.py"
    replace_once(
        path,
        "_cached_key: str | None = None\n\n_COOLDOWN_SECONDS = 300",
        '''_cached_key: str | None = None


def _is_vertex_express_key(value: str) -> bool:
    """AQ.* keys authenticate Vertex AI Express Mode, not Gemini Developer API."""
    return str(value or "").strip().startswith("AQ.")


_COOLDOWN_SECONDS = 300''',
        "Gemini detect AQ key",
    )
    replace_once(
        path,
        "    return genai.Client(\n        api_key=key,\n        http_options=gtypes.HttpOptions(timeout=max(MIN_TIMEOUT_MS, int(timeout_ms))),\n    )",
        "    http_options = gtypes.HttpOptions(\n        timeout=max(MIN_TIMEOUT_MS, int(timeout_ms))\n    )\n    if _is_vertex_express_key(key):\n        return genai.Client(vertexai=True, api_key=key, http_options=http_options)\n    return genai.Client(api_key=key, http_options=http_options)",
        "Gemini SDK Vertex Express client",
    )
    replace_once(
        path,
        '    cl = genai.Client(api_key=key, http_options={"api_version": "v1beta"})',
        '    if _is_vertex_express_key(key):\n        raise RuntimeError(\n            "Gemini Live API não está disponível no Vertex AI Express Mode (chaves AQ.*). "\n            "Configure gemini_live_api_key com uma chave Gemini Developer API separada."\n        )\n    cl = genai.Client(api_key=key, http_options={"api_version": "v1beta"})',
        "Live não tentar autenticar com AQ key",
    )
    old = '''    ladder = _LADDERS.get(tier)
    if ladder is None:
        ladder = (tier,) + tuple(m for m in _LADDERS[SMART] if m != tier)

    resolved_key = key or api_key()'''
    new = '''    resolved_key = key or api_key()
    if _is_vertex_express_key(resolved_key):
        # Only the Express Mode model catalogue is valid for AQ.* credentials.
        ladder = ("gemini-2.5-flash", "gemini-2.5-flash-lite")
    else:
        ladder = _LADDERS.get(tier)
        if ladder is None:
            ladder = (tier,) + tuple(m for m in _LADDERS[SMART] if m != tier)'''
    replace_once(path, old, new, "Gemini Express model ladder")


def patch_dashboard(root: Path) -> None:
    path = root / "dashboard" / "server.py"
    replace_once(
        path,
        "        self._pc_audio_channels = 2\n        self._pc_audio_available = False",
        "        self._pc_audio_channels = 2\n        self._pc_audio_rate = 48000\n        self._pc_audio_available = False",
        "Dashboard audio sample-rate setting",
    )
    replace_once(
        path,
        'await websocket.send_json({"type": "audio_format", "rate": 48000, "channels": self._pc_audio_channels, "encoding": "s16le", "available": self._pc_audio_available})',
        'await websocket.send_json({"type": "audio_format", "rate": getattr(self, "_pc_audio_rate", 48000), "channels": self._pc_audio_channels, "encoding": "s16le", "available": self._pc_audio_available})',
        "Dashboard dynamic PCM format",
    )


def patch_mobile_html(root: Path) -> None:
    path = root / "dashboard" / "static" / "jarvis_app.html"
    old = '''async function autoConnect() {
  let tok = '';
  try { tok = localStorage.getItem('jarvis_token') || sessionStorage.getItem('jarvis_token') || ''; } catch {
    try { tok = sessionStorage.getItem('jarvis_token') || ''; } catch {}
  }
  if (tok) {'''
    new = '''async function autoConnect() {
  let tok = '';
  // Termux launcher passes a short-lived random session token in the URL.
  // Consume it once, persist it for reconnects, then remove it from browser history.
  try {
    const launchUrl = new URL(location.href);
    tok = launchUrl.searchParams.get('token') || '';
    if (tok) {
      localStorage.setItem('jarvis_token', tok);
      sessionStorage.setItem('jarvis_token', tok);
      launchUrl.searchParams.delete('token');
      history.replaceState({}, '', launchUrl.pathname + launchUrl.search + launchUrl.hash);
    }
  } catch {}
  if (!tok) {
    try { tok = localStorage.getItem('jarvis_token') || sessionStorage.getItem('jarvis_token') || ''; } catch {
      try { tok = sessionStorage.getItem('jarvis_token') || ''; } catch {}
    }
  }
  if (tok) {'''
    replace_once(path, old, new, "HUD auto-login via query token")
    old_mic = """  try {
    phoneMicStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      video: false
    });
  } catch (e) {"""
    new_mic = """  // Android Termux runtime exposes whether a Gemini Live credential is configured.
  // Desktop installs do not expose this endpoint, so the existing desktop path is unchanged.
  try {
    const liveStatus = await fetch('/api/android-live-status', {
      headers: { Authorization: 'Bearer ' + token }, cache: 'no-store'
    });
    if (liveStatus.ok) {
      const capabilities = await liveStatus.json();
      if (capabilities.live_available === false) {
        if (st) st.textContent = capabilities.live_reason || 'Gemini Live não está configurado.';
        return;
      }
    }
  } catch {}
  try {
    phoneMicStream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, channelCount: 1 },
      video: false
    });
  } catch (e) {"""
    replace_once(path, old_mic, new_mic, "HUD impede envio de microfone sem credencial Live")
    old_audio = """function ensurePcAudioOn() {
  try {
    if (!token) return;
    if (audioSocket && audioSocket.readyState === WebSocket.OPEN) return;
    if (audioSocket) return;
    togglePcAudio();
  } catch (e) {}
}"""
    new_audio = """function ensurePcAudioOn() {
  try {
    if (!token) return;
    fetch('/api/android-live-status', {
      headers: { Authorization: 'Bearer ' + token }, cache: 'no-store'
    }).then(async response => {
      if (response.ok) {
        const capabilities = await response.json();
        if (capabilities.audio_output === 'ffmpeg-pulseaudio') {
          setAudioStatus('Áudio Gemini reproduzido no Android via FFmpeg/PulseAudio.');
          return;
        }
      }
      if (audioSocket && audioSocket.readyState === WebSocket.OPEN) return;
      if (audioSocket) return;
      togglePcAudio();
    }).catch(() => {
      if (audioSocket && audioSocket.readyState === WebSocket.OPEN) return;
      if (audioSocket) return;
      togglePcAudio();
    });
  } catch (e) {}
}"""
    replace_once(path, old_audio, new_audio, "HUD evita áudio duplicado com PulseAudio local")


def patch_main_guard(root: Path) -> None:
    path = root / "main.py"
    old = '''                    client = genai.Client(
                        api_key=_get_api_key(),
                        http_options={"api_version": "v1alpha" if self._enhanced_live else "v1beta"}
                    )'''
    new = '''                    _live_api_key = _get_api_key()
                    if _live_api_key.startswith("AQ."):
                        raise RuntimeError(
                            "A chave AQ. é do Vertex AI Express Mode e não autentica Gemini Live. "
                            "Use run_android.py para chat AQ. no Termux ou configure uma chave Live separada."
                        )
                    client = genai.Client(
                        api_key=_live_api_key,
                        http_options={"api_version": "v1alpha" if self._enhanced_live else "v1beta"}
                    )'''
    replace_once(path, old, new, "main.py mensagem clara para AQ no modo Live")


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path.cwd()).expanduser().resolve()
    required = [root / "core" / "gemini.py", root / "dashboard" / "server.py",
                root / "dashboard" / "static" / "jarvis_app.html", root / "main.py"]
    missing = [str(p) for p in required if not p.is_file()]
    if missing:
        print("[patch] Projeto J.A.R.V.I.S inválido. Arquivos ausentes:")
        print("\n".join(missing))
        return 2
    patch_gemini(root)
    patch_dashboard(root)
    patch_mobile_html(root)
    patch_main_guard(root)
    print("[patch] Correções Android aplicadas. Backups *.pre-android preservados.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
