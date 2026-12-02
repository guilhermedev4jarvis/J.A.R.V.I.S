"""Fullscreen Windows boot selector — JarvisOS vs normal Explorer.

Runs before/instead of explorer when Winlogon Shell points here.
Keys: 1 = JarvisOS, 2 = Windows normal, Ctrl+Alt+W = emergency explorer.
Configurable timer (default 10s) from config/ui_theme.json.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _theme() -> dict:
    try:
        p = ROOT / "config" / "ui_theme.json"
        if p.is_file():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {"boot_timeout_sec": 5, "boot_default": "windows", "primary": "#00e5ff"}


def _telemetry_line() -> str:
    parts = []
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, check=False,
        )
        if r.returncode == 0 and r.stdout.strip():
            parts.append("GPU " + r.stdout.strip()[:80])
    except Exception:
        parts.append("GPU —")
    j = Path("J:/")
    parts.append("J: OK" if j.exists() else "J: offline")
    try:
        import psutil
        parts.append(f"CPU {psutil.cpu_percent(0.1):.0f}%")
        parts.append(f"RAM {psutil.virtual_memory().percent:.0f}%")
    except Exception:
        pass
    return "  ·  ".join(parts)


def _start_explorer():
    """Ensure desktop shell is up — never leave a black screen."""
    windir = os.environ.get("WINDIR", r"C:\Windows")
    explorer = str(Path(windir) / "explorer.exe")
    # If explorer already running, still try to spawn shell surfaces when missing
    try:
        import psutil
        running = any((pr.info.get("name") or "").lower() == "explorer.exe"
                      for pr in psutil.process_iter(["name"]))
    except Exception:
        running = False
    if not running:
        subprocess.Popen([explorer], cwd=os.environ.get("USERPROFILE") or None)
    else:
        # Re-signal shell (safe no-op if already healthy)
        try:
            subprocess.Popen([explorer], cwd=os.environ.get("USERPROFILE") or None)
        except Exception:
            pass


def _start_jarvisos():
    """JarvisOS as overlay — ALWAYS keep Windows shell (taskbar/desktop)."""
    # Do NOT replace explorer; run side-by-side so Shell_TrayWnd stays alive.
    try:
        _start_explorer()
    except Exception:
        pass
    os.environ.setdefault("JARVIS_TRUST_SESSION", "1")
    os.environ.setdefault("JARVIS_KEEP_EXPLORER", "1")
    """Boot Selector -> cinematic Pre-Boot Loading -> HUD."""
    try:
        from core.paths import ensure_data_layout, ollama_models_dir
        ensure_data_layout()
        os.environ.setdefault("JARVIS_DATA_DIR", str(Path("J:/Jarvis_Memory") if Path("J:/").exists() else ROOT))
        os.environ.setdefault("OLLAMA_MODELS", str(ollama_models_dir()))
    except Exception:
        pass
    os.environ["JARVIS_KIOSK"] = "1"
    os.environ["JARVIS_OFFLINE"] = os.environ.get("JARVIS_OFFLINE", "1")
    os.environ.setdefault("LLM_MODEL", "jarvis-os-coder")
    os.environ.setdefault("OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")
    os.environ.setdefault("OLLAMA_FLASH_ATTENTION", "1")
    # Cinematic pre-boot (stages + greeting + main HUD)
    try:
        from main.preboot_loading_screen import run_gui as preboot_run
        code = preboot_run(overall_timeout=45.0)
        if code == 2:
            # aborted to Windows
            return
        return
    except Exception:
        pass
    # Fallback without preboot UI
    bat = ROOT / "INICIAR_OFFLINE.bat"
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    if not py.is_file():
        py = Path(sys.executable)
    try:
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
    try:
        from core.paths import get_data_dir
        log_dir = get_data_dir() / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_path = log_dir / "pwa_server.log"
    except Exception:
        log_path = ROOT / "pwa_server.log"
    try:
        kw = {"cwd": str(ROOT), "stdout": open(log_path, "a", encoding="utf-8"),
              "stderr": subprocess.STDOUT}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000
        subprocess.Popen([str(py), "-m", "server"], **kw)
    except Exception:
        pass
    if bat.is_file():
        subprocess.Popen(["cmd", "/c", str(bat)], cwd=str(ROOT))
    else:
        subprocess.Popen([str(py), "-m", "main"], cwd=str(ROOT))


def run_gui() -> int:
    try:
        from PyQt6.QtCore import Qt, QTimer, QPointF
        from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient, QKeySequence, QShortcut
        from PyQt6.QtWidgets import QApplication, QWidget, QVBoxLayout, QLabel, QPushButton, QHBoxLayout
    except ImportError:
        # Headless fallback: default to jarvisos after printing options
        print("JarvisOS Boot Selector (sem PyQt6)")
        print("1) JarvisOS  2) Windows Normal")
        choice = _theme().get("boot_default", "jarvisos")
        if choice == "windows":
            _start_explorer()
        else:
            _start_jarvisos()
        return 0

    theme = _theme()
    timeout = int(theme.get("boot_timeout_sec") or 10)
    default = (theme.get("boot_default") or "jarvisos").lower()
    primary = theme.get("primary") or "#00e5ff"

    app = QApplication(sys.argv)
    chosen = {"value": None}

    class Boot(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("JarvisOS Boot")
            self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
            self.showFullScreen()
            self._angle = 0
            self._remaining = timeout
            self._armed = True
            lay = QVBoxLayout(self)
            lay.setContentsMargins(80, 60, 80, 60)
            title = QLabel("JARVIS OS")
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setStyleSheet(f"color:{primary};font-size:42px;font-weight:700;letter-spacing:6px;")
            sub = QLabel("Seletor de Sistema  ·  RTX 4050  ·  Mini Data Center")
            sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
            sub.setStyleSheet("color:#8ab4c8;font-size:16px;")
            self.tele = QLabel(_telemetry_line())
            self.tele.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.tele.setStyleSheet("color:#6a8a9a;font-size:13px;margin-top:8px;")
            self.timer_lbl = QLabel(f"Início automático em {self._remaining}s  ·  mova o mouse ou tecle para cancelar")
            self.timer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.timer_lbl.setStyleSheet("color:#5a7a8a;font-size:12px;")
            row = QHBoxLayout()
            self.btn_j = QPushButton("[ 1 ]  INICIAR JARVIS OS")
            self.btn_w = QPushButton("[ 2 ]  INICIAR WINDOWS NORMAL")
            for b in (self.btn_j, self.btn_w):
                b.setMinimumHeight(72)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_j.setStyleSheet(
                f"QPushButton{{background:#0a2030;color:{primary};border:2px solid {primary};"
                f"border-radius:8px;font-size:18px;font-weight:600;padding:16px;}}"
                f"QPushButton:hover{{background:#123040;}}"
            )
            self.btn_w.setStyleSheet(
                "QPushButton{background:#15202b;color:#cde;border:2px solid #3a5a6a;"
                "border-radius:8px;font-size:18px;font-weight:600;padding:16px;}"
                "QPushButton:hover{background:#1c2c38;}"
            )
            self.btn_j.clicked.connect(lambda: self._pick("jarvisos"))
            self.btn_w.clicked.connect(lambda: self._pick("windows"))
            row.addWidget(self.btn_j)
            row.addWidget(self.btn_w)
            lay.addStretch(1)
            lay.addWidget(title)
            lay.addWidget(sub)
            lay.addWidget(self.tele)
            lay.addSpacing(24)
            lay.addLayout(row)
            lay.addSpacing(12)
            lay.addWidget(self.timer_lbl)
            lay.addStretch(2)
            self.setStyleSheet("background-color:#050b12;")
            QShortcut(QKeySequence("1"), self, activated=lambda: self._pick("jarvisos"))
            QShortcut(QKeySequence("2"), self, activated=lambda: self._pick("windows"))
            QShortcut(QKeySequence("Ctrl+Alt+W"), self, activated=lambda: self._pick("windows"))
            self._tick = QTimer(self)
            self._tick.timeout.connect(self._on_tick)
            self._tick.start(1000)
            self._anim = QTimer(self)
            self._anim.timeout.connect(self._pulse)
            self._anim.start(40)

        def _pulse(self):
            self._angle = (self._angle + 4) % 360
            self.update()

        def paintEvent(self, ev):
            super().paintEvent(ev)
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            cx, cy = self.width() // 2, int(self.height() * 0.22)
            grad = QRadialGradient(QPointF(cx, cy), 120)
            grad.setColorAt(0, QColor(primary))
            grad.setColorAt(1, QColor(0, 0, 0, 0))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(grad)
            p.setOpacity(0.25 + 0.15 * abs((self._angle % 180) - 90) / 90)
            p.drawEllipse(QPointF(cx, cy), 90, 90)
            p.setOpacity(1.0)
            pen = QPen(QColor(primary))
            pen.setWidth(2)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), 40 + (self._angle % 20), 40 + (self._angle % 20))

        def _cancel_timer(self):
            self._armed = False
            self.timer_lbl.setText("Temporizador cancelado — escolha uma opção")

        def mouseMoveEvent(self, ev):
            self._cancel_timer()
            super().mouseMoveEvent(ev)

        def keyPressEvent(self, ev):
            self._cancel_timer()
            super().keyPressEvent(ev)

        def _on_tick(self):
            if not self._armed:
                return
            self._remaining -= 1
            if self._remaining <= 0:
                self._pick(default)
                return
            self.timer_lbl.setText(
                f"Início automático ({default}) em {self._remaining}s  ·  mova o mouse ou tecle para cancelar"
            )

        def _pick(self, mode: str):
            if chosen["value"]:
                return
            chosen["value"] = mode
            self._tick.stop()
            self.close()
            app.quit()

    w = Boot()
    w.show()
    app.exec()
    mode = chosen["value"] or default
    if mode == "windows":
        _start_explorer()
    else:
        _start_jarvisos()
    return 0


if __name__ == "__main__":
    raise SystemExit(run_gui())
