"""Cinematic pre-boot controller — Jarvis Windows Edition.

Stage flow (deterministic, non-blocking GUI thread):
  2) Fullscreen black WebView → dashboard/static/preboot_ollama.html
     + parallel Ollama warmup /api/tags + /api/generate (keep_alive -1)
  3) Crossfade → dashboard/static/jarvis_intro_animation.html + TTS greeting
  4) Destroy WebView → launch main HUD (ui)

Hard guarantees:
  - Ollama timeout 45s → cloud fallback flag, still continues intro/HUD
  - Window/page background #000000 (no white flash)
  - Network thread → UI only via pyqtSignal
  - Missing media/HTML resolved via core.paths / package static fallbacks
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_TIMEOUT_SEC = float(os.getenv("JARVIS_OLLAMA_BOOT_TIMEOUT", "45"))
INTRO_SAFETY_SEC = 6.0
MIN_PREBOOT_VISIBLE_MS = 2500

DEFAULT_GREETING = (
    "Todos os sistemas operacionais e núcleo neural online, senhor."
)


# ---------------------------------------------------------------------------
# Path resolution (dev + frozen)
# ---------------------------------------------------------------------------

def _static_root() -> Path:
    candidates = [
        ROOT / "dashboard" / "static",
        ROOT / "server" / "static",
        Path(getattr(sys, "_MEIPASS", ROOT)) / "dashboard" / "static",
        Path(getattr(sys, "_MEIPASS", ROOT)) / "static",
    ]
    try:
        from core.paths import get_base_dir
        candidates.insert(0, get_base_dir() / "dashboard" / "static")
    except Exception:
        pass
    for c in candidates:
        if c.is_dir():
            return c
    return ROOT / "dashboard" / "static"


def resolve_preboot_html() -> Path:
    p = _static_root() / "preboot_ollama.html"
    return p


def resolve_intro_html() -> Path:
    return _static_root() / "jarvis_intro_animation.html"


def resolve_boot_video() -> Path | None:
    for rel in (
        "assets/jarvis_boot_loop.mp4",
        "assets/jarvis_boot.mp4",
        "jarvis_boot_loop.mp4",
    ):
        p = _static_root() / rel
        if p.is_file():
            return p
    return None


def path_to_file_url(path: Path) -> str:
    return path.resolve().as_uri()


# ---------------------------------------------------------------------------
# Ollama warmup (worker thread only)
# ---------------------------------------------------------------------------

def _http_json(url: str, data: dict | None = None, timeout: float = 8.0) -> tuple[int, Any]:
    try:
        body = None
        headers = {"Content-Type": "application/json"}
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method="POST" if body else "GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                return resp.status, json.loads(raw) if raw else {}
            except Exception:
                return resp.status, raw
    except urllib.error.HTTPError as e:
        return int(e.code), str(e)
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"


def ensure_ollama_serve() -> None:
    code, _ = _http_json(f"{OLLAMA_HOST}/api/tags", timeout=2.0)
    if code == 200:
        return
    try:
        kw: dict[str, Any] = {
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if os.name == "nt":
            kw["creationflags"] = 0x08000000
        subprocess.Popen(["ollama", "serve"], **kw)
    except Exception:
        pass
    # optional project warmup script (non-blocking)
    ps1 = ROOT / "scripts" / "jarvis_ollama_warmup.ps1"
    if ps1.is_file() and os.name == "nt":
        try:
            subprocess.Popen(
                [
                    "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-WindowStyle", "Hidden", "-File", str(ps1),
                ],
                creationflags=0x08000000,
            )
        except Exception:
            pass


def ollama_warmup_loop(
    on_status: Callable[[int, str], None],
    *,
    overall_timeout: float = OLLAMA_TIMEOUT_SEC,
    stop_event: threading.Event | None = None,
) -> dict[str, Any]:
    """Poll tags + generate. Calls on_status(percent, text) from worker thread."""
    t0 = time.time()
    stop_event = stop_event or threading.Event()
    model = os.getenv("LLM_MODEL") or "jarvis-os-coder"
    result: dict[str, Any] = {"ok": False, "fallback_cloud": False, "model": model}

    def timed_out() -> bool:
        return (time.time() - t0) >= overall_timeout or stop_event.is_set()

    on_status(5, "INICIALIZANDO SUBSISTEMAS J.A.R.V.I.S...")
    ensure_ollama_serve()
    on_status(12, "VERIFICANDO DAEMON OLLAMA...")

    tags_ok = False
    while not timed_out():
        code, _ = _http_json(f"{OLLAMA_HOST}/api/tags", timeout=2.0)
        if code == 200:
            tags_ok = True
            break
        on_status(18, "AGUARDANDO OLLAMA SERVE...")
        time.sleep(0.5)

    if not tags_ok:
        on_status(35, "NÚCLEO LOCAL INDISPONÍVEL - ATIVANDO FALLBACK EM NUVEM")
        result["fallback_cloud"] = True
        _set_cloud_fallback(True)
        on_status(100, "FALLBACK EM NUVEM PRONTO")
        return result

    on_status(40, "DAEMON ONLINE — ALOCANDO VRAM RTX...")
    # light generate to pin model with keep_alive -1
    payload = {
        "model": model,
        "prompt": "ok",
        "stream": False,
        "keep_alive": -1,
    }
    on_status(55, f"CARREGANDO MODELO {model}...")
    code, body = _http_json(f"{OLLAMA_HOST}/api/generate", data=payload, timeout=min(30.0, overall_timeout))
    if code != 200:
        # try base qwen name
        payload["model"] = "qwen2.5-coder:7b"
        on_status(60, "TENTANDO qwen2.5-coder:7b...")
        code, body = _http_json(f"{OLLAMA_HOST}/api/generate", data=payload, timeout=min(30.0, max(5.0, overall_timeout - (time.time() - t0))))

    if code == 200:
        on_status(85, "MODELO RESIDENTE NA VRAM (keep_alive=-1)")
        result["ok"] = True
    else:
        on_status(85, "NÚCLEO LOCAL INDISPONÍVEL - ATIVANDO FALLBACK EM NUVEM")
        result["fallback_cloud"] = True
        _set_cloud_fallback(True)

    # TTS provider probe (non-fatal)
    on_status(92, "VALIDANDO SÍNTESE DE VOZ...")
    try:
        import importlib.util
        has_piper = importlib.util.find_spec("providers.tts_piper") is not None
        has_sys = importlib.util.find_spec("providers.tts_system") is not None
        result["tts"] = {"piper": has_piper, "system": has_sys}
    except Exception:
        result["tts"] = {}

    on_status(100, "NÚCLEO NEURAL PRONTO" if result["ok"] else "BOOT COM FALLBACK")
    result["elapsed"] = round(time.time() - t0, 2)
    return result


def _set_cloud_fallback(enabled: bool) -> None:
    try:
        from core import network_fallback
        if hasattr(network_fallback, "set_force_cloud"):
            network_fallback.set_force_cloud(enabled)
        elif hasattr(network_fallback, "set_mode"):
            network_fallback.set_mode("cloud" if enabled else "local")
    except Exception:
        pass
    os.environ["JARVIS_FORCE_CLOUD"] = "1" if enabled else "0"
    if enabled:
        os.environ["JARVIS_OFFLINE"] = "0"


def speak_greeting(text: str = DEFAULT_GREETING) -> None:
    """Best-effort offline TTS in a daemon thread (never blocks UI)."""

    def _run() -> None:
        # Prefer Piper + emotion normal
        try:
            from providers.tts_emotion import resolve_urgency
            _ = resolve_urgency("normal")
        except Exception:
            pass
        try:
            from providers import tts_piper
            if hasattr(tts_piper, "speak"):
                tts_piper.speak(text)
                return
            if hasattr(tts_piper, "synthesize"):
                tts_piper.synthesize(text)
                return
        except Exception:
            pass
        if os.name == "nt":
            try:
                safe = text[:180].replace("'", "")
                ps = (
                    "Add-Type -AssemblyName System.Speech; "
                    "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                    f"$s.Speak([string]'{safe}');"
                )
                subprocess.run(
                    ["powershell", "-NoProfile", "-Command", ps],
                    timeout=20,
                    capture_output=True,
                    creationflags=0x08000000,
                )
            except Exception:
                pass

    threading.Thread(target=_run, name="jarvis-boot-tts", daemon=True).start()


def launch_main_hud() -> None:
    """Stage 4 — only spawn main if not embedded in lifecycle loading."""
    if (os.getenv("JARVIS_LOADING_ONLY") or "").strip() in ("1", "true", "yes"):
        return

    env = os.environ.copy()
    env["JARVIS_KIOSK"] = "1"
    env.setdefault("JARVIS_OFFLINE", env.get("JARVIS_OFFLINE", "1"))
    env.setdefault("LLM_MODEL", "jarvis-os-coder")
    env.setdefault("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
    env.setdefault("OLLAMA_FLASH_ATTENTION", "1")
    env["JARVIS_SKIP_PREBOOT"] = "1"

    py = ROOT / ".venv" / "Scripts" / "python.exe"
    if not py.is_file():
        py = Path(sys.executable)

    # Prefer ui.app if present, else main
    targets = [
        [str(py), "-m", "ui.app"],
        [str(py), "-m", "main"],
    ]
    bat = ROOT / "INICIAR_OFFLINE.bat"
    try:
        if bat.is_file() and os.name == "nt":
            # INICIAR_OFFLINE may re-call preboot via main; set skip env for children
            subprocess.Popen(["cmd", "/c", str(bat)], cwd=str(ROOT), env=env)
            return
    except Exception:
        pass
    for cmd in targets:
        try:
            subprocess.Popen(cmd, cwd=str(ROOT), env=env)
            return
        except Exception:
            continue


# ---------------------------------------------------------------------------
# GUI — WebEngine preferred, QText fallback
# ---------------------------------------------------------------------------


def _build_native_cinematic(parent_widget):
    """Fullscreen painter animation when QtWebEngine is unavailable — ALWAYS visible."""
    from PyQt6.QtCore import Qt, QTimer, QRectF
    from PyQt6.QtGui import QColor, QPainter, QPen, QFont, QRadialGradient
    from PyQt6.QtWidgets import QWidget, QVBoxLayout, QLabel

    class NativeCinematic(QWidget):
        def __init__(self):
            super().__init__()
            self.setStyleSheet("background:#000000;")
            self._angle = 0.0
            self._pct = 0
            self._msg = "INICIALIZANDO SUBSISTEMAS J.A.R.V.I.S..."
            self._phase = "preboot"  # preboot | intro
            self._tick = QTimer(self)
            self._tick.timeout.connect(self._on_tick)
            self._tick.start(16)
            self._label = QLabel(self)
            self._label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            self._label.setStyleSheet("color:#00f3ff;font-family:Consolas;font-size:14px;padding:24px;")
            self._label.setText(self._msg)
            lay = QVBoxLayout(self)
            lay.addStretch(1)
            lay.addWidget(self._label)

        def set_status(self, percent: int, text: str):
            self._pct = int(percent)
            if text:
                self._msg = text
            self._label.setText(f"{self._msg}  ·  {self._pct}%")
            self.update()

        def set_phase(self, phase: str):
            self._phase = phase
            self.update()

        def _on_tick(self):
            self._angle += 2.2
            self.update()

        def paintEvent(self, event):
            p = QPainter(self)
            p.fillRect(self.rect(), QColor(0, 0, 0))
            cx, cy = self.width() / 2, self.height() / 2
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            # rings
            for i, radius in enumerate((90, 130, 175, 220, 270)):
                pen = QPen(QColor(0, 243, 255, 40 + i * 25))
                pen.setWidth(2 if i % 2 == 0 else 1)
                p.setPen(pen)
                p.save()
                p.translate(cx, cy)
                p.rotate(self._angle * (1 if i % 2 == 0 else -1) * (0.3 + i * 0.1))
                p.drawEllipse(QRectF(-radius, -radius, radius * 2, radius * 2))
                p.restore()
            # core
            g = QRadialGradient(cx, cy, 70)
            g.setColorAt(0, QColor(255, 220, 120, 230))
            g.setColorAt(0.4, QColor(255, 170, 0, 160))
            g.setColorAt(1, QColor(0, 0, 0, 0))
            p.setBrush(g)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QRectF(cx - 55, cy - 55, 110, 110))
            # title
            p.setPen(QColor(0, 243, 255))
            p.setFont(QFont("Consolas", 12, QFont.Weight.Bold))
            title = "STARK INDUSTRIES // J.A.R.V.I.S. NEURAL CORE" if self._phase == "intro" else "Jarvis // PRE-BOOT"
            p.drawText(self.rect().adjusted(0, 40, 0, 0), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, title)
            p.end()

    w = NativeCinematic()
    return w


def run_gui(*, overall_timeout: float = OLLAMA_TIMEOUT_SEC) -> int:
    # Skip heavy UI when env set (debug / recovery)
    # Só pula UI se explicitamente pedido E não forçado
    _skip = (os.getenv("JARVIS_SKIP_PREBOOT_UI") or "").strip().lower() in ("1", "true", "yes")
    _force = (os.getenv("JARVIS_FORCE_PREBOOT") or "1").strip().lower() in ("1", "true", "yes", "")
    if _skip and not _force:
        ollama_warmup_loop(lambda p, t: None, overall_timeout=min(15.0, overall_timeout))
        speak_greeting()
        launch_main_hud()
        return 0

    """
    Fullscreen cinematic pre-boot.
    Returns: 0 = HUD launched, 2 = aborted to Windows explorer.
    """
    try:
        from PyQt6.QtCore import Qt, QTimer, QUrl, pyqtSignal, QObject
        from PyQt6.QtGui import QColor, QKeySequence, QShortcut
        from PyQt6.QtWidgets import QApplication, QMainWindow, QVBoxLayout, QWidget, QLabel
    except ImportError:
        # Headless: still warmup then HUD
        ollama_warmup_loop(lambda p, t: None, overall_timeout=min(overall_timeout, 20))
        speak_greeting()
        launch_main_hud()
        return 0

    app = QApplication.instance() or QApplication(sys.argv)
    # Dark palette — reduces white flash risk before first paint
    try:
        from PyQt6.QtGui import QPalette
        pal = app.palette()
        pal.setColor(QPalette.ColorRole.Window, QColor("#000000"))
        pal.setColor(QPalette.ColorRole.Base, QColor("#000000"))
        app.setPalette(pal)
    except Exception:
        pass

    class Bus(QObject):
        status = pyqtSignal(int, str)
        warmup_done = pyqtSignal(object)
        intro_finished = pyqtSignal()
        abort = pyqtSignal()

    bus = Bus()
    state = {"aborted": False, "stage": "preboot", "warmup": None}

    # --- WebEngine view ---
    web = None
    use_web = False
    try:
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        from PyQt6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage

        class BootPage(QWebEnginePage):
            def javaScriptConsoleMessage(self, level, message, lineNumber, sourceID):
                # Detect title / ready hooks indirectly via run JS polling
                pass

        web = QWebEngineView()
        page = BootPage(web)
        web.setPage(page)
        try:
            web.page().setBackgroundColor(QColor("#000000"))
        except Exception:
            pass
        try:
            s = web.settings()
            s.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)
            s.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
            s.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        except Exception:
            pass
        use_web = True
    except Exception:
        use_web = False

    class PreBootWindow(QMainWindow):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Jarvis")
            self.setWindowFlags(
                Qt.WindowType.FramelessWindowHint
                | Qt.WindowType.WindowStaysOnTopHint
            )
            self.setStyleSheet("background-color:#000000;")
            central = QWidget()
            central.setStyleSheet("background-color:#000000;")
            lay = QVBoxLayout(central)
            lay.setContentsMargins(0, 0, 0, 0)
            if use_web and web is not None:
                lay.addWidget(web)
            else:
                self._fallback = _build_native_cinematic(self)
                lay.addWidget(self._fallback)
                self._native = self._fallback
            self.setCentralWidget(central)
            QShortcut(QKeySequence("Esc"), self, activated=self._abort)
            QShortcut(QKeySequence("Ctrl+Alt+W"), self, activated=self._abort)

        def _abort(self):
            state["aborted"] = True
            bus.abort.emit()

    win = PreBootWindow()
    win.showFullScreen()
    # force black immediately
    win.setStyleSheet("background-color:#000000;")

    def load_html(path: Path) -> None:
        if use_web and web is not None and path.is_file():
            web.setUrl(QUrl.fromLocalFile(str(path.resolve())))
        elif not use_web:
            win._fallback.setText(f"J.A.R.V.I.S.\n{path.name}")

    preboot_html = resolve_preboot_html()
    intro_html = resolve_intro_html()
    if preboot_html.is_file():
        load_html(preboot_html)
    else:
        # minimal inline black page
        if use_web and web is not None:
            web.setHtml(
                "<html><body style='background:#000;color:#00f3ff;font-family:monospace;"
                "display:flex;align-items:center;justify-content:center;height:100vh'>"
                "J.A.R.V.I.S. PRE-BOOT</body></html>"
            )

    def inject_status(percent: int, text: str) -> None:
        if state["aborted"]:
            return
        if use_web and web is not None:
            # safe JS string
            safe = text.replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ")
            js = f"try{{window.updateBootStatus({int(percent)}, '{safe}');}}catch(e){{}}"
            try:
                web.page().runJavaScript(js)
            except Exception:
                pass
        else:
            try:
                if hasattr(win._fallback, "set_status"):
                    win._fallback.set_status(int(percent), str(text))
                else:
                    win._fallback.setText(f"{percent}%\n{text}")
            except Exception:
                pass

    bus.status.connect(inject_status)

    def on_warmup_done(result: object) -> None:
        if state["aborted"]:
            return
        state["warmup"] = result
        state["stage"] = "intro"
        try:
            if hasattr(win, "_fallback") and hasattr(win._fallback, "set_phase"):
                win._fallback.set_phase("intro")
        except Exception:
            pass
        # Stage 3 — intro animation
        if intro_html.is_file():
            load_html(intro_html)
        else:
            inject_status(100, "INTRO INDISPONÍVEL — SEGUINDO PARA HUD")
        speak_greeting(DEFAULT_GREETING)
        # Poll JS ready / title
        deadline = {"t": time.time() + INTRO_SAFETY_SEC}

        def poll_intro():
            if state["aborted"] or state["stage"] != "intro":
                return
            if time.time() >= deadline["t"]:
                bus.intro_finished.emit()
                return
            if use_web and web is not None:
                def _check(title):
                    if title and "JARVIS_READY" in str(title):
                        bus.intro_finished.emit()
                try:
                    web.page().runJavaScript("document.title", _check)
                    web.page().runJavaScript(
                        "window.onJarvisIntroFinished = function(){ document.title='JARVIS_READY'; };"
                    )
                except Exception:
                    pass
                QTimer.singleShot(250, poll_intro)
            else:
                QTimer.singleShot(int(INTRO_SAFETY_SEC * 1000), lambda: bus.intro_finished.emit())

        QTimer.singleShot(400, poll_intro)

    bus.warmup_done.connect(on_warmup_done)

    def on_intro_finished() -> None:
        if state["aborted"]:
            return
        if state["stage"] == "hud":
            return
        state["stage"] = "hud"
        # Stage 4
        try:
            if web is not None:
                web.setUrl(QUrl("about:blank"))
                web.deleteLater()
        except Exception:
            pass
        win.close()
        if (os.getenv("JARVIS_LOADING_ONLY") or "").strip() not in ("1", "true", "yes"):
            launch_main_hud()
        QTimer.singleShot(200, app.quit)

    bus.intro_finished.connect(on_intro_finished)

    def on_abort() -> None:
        state["aborted"] = True
        try:
            win.close()
        except Exception:
            pass
        try:
            windir = os.environ.get("WINDIR", r"C:\Windows")
            subprocess.Popen([str(Path(windir) / "explorer.exe")])
        except Exception:
            pass
        app.quit()

    bus.abort.connect(on_abort)

    # Skip intro on click after warmup via JS is handled; also allow Enter
    QShortcut(QKeySequence("Return"), win, activated=lambda: bus.intro_finished.emit() if state["stage"] == "intro" else None)

    def worker():
        def status(p, t):
            bus.status.emit(int(p), str(t))

        res = ollama_warmup_loop(status, overall_timeout=overall_timeout)
        bus.warmup_done.emit(res)

    threading.Thread(target=worker, name="ollama-warmup", daemon=True).start()

    app.exec()
    if state["aborted"]:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(run_gui())
