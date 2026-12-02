from __future__ import annotations

import json
import colorsys
import math
import os
import platform
import random
import re
import subprocess
import sys
import threading
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

import psutil

if platform.system() == "Windows":
    _WIN_HIDE: dict = {"creationflags": subprocess.CREATE_NO_WINDOW}
else:
    _WIN_HIDE: dict = {}

# Live MainWindow registry — actions (worker threads) use this to request
# the native password overlay without holding a JarvisUI reference.
_ACTIVE_MAIN_WINDOW = None


def get_active_main_window():
    """Return the live MainWindow, if the UI is up."""
    global _ACTIVE_MAIN_WINDOW
    w = _ACTIVE_MAIN_WINDOW
    if w is not None:
        try:
            # Widget may have been destroyed
            if not w.isVisible() and w.parent() is None:
                pass
            return w
        except Exception:
            _ACTIVE_MAIN_WINDOW = None
    try:
        from PyQt6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            for tw in app.topLevelWidgets():
                if tw.__class__.__name__ == "MainWindow" or hasattr(tw, "_password_prompt_sig"):
                    _ACTIVE_MAIN_WINDOW = tw
                    return tw
    except Exception:
        pass
    return None


def request_owner_password_from_ui(
    timeout: float = 120.0,
    title: str = "",
    detail: str = "",
) -> str | None:
    """Thread-safe password prompt via the live MainWindow overlay."""
    import threading as _threading
    w = get_active_main_window()
    if w is None:
        return None
    result = {
        "password": "",
        "accepted": False,
        "title": str(title or ""),
        "detail": str(detail or ""),
    }
    completed = _threading.Event()
    try:
        # Prefer signal (correct thread affinity)
        if hasattr(w, "_password_prompt_sig"):
            w._password_prompt_sig.emit(completed, result)
            if not completed.wait(max(1.0, float(timeout))):
                return None
            return result.get("password") if result.get("accepted") else None
    except Exception:
        pass
    return None


# Qt's video backend prints the ffmpeg stream banner — codec, bitrate, the
# whole signed googlevideo URL — to the console for every stream it opens. That
# is two screenfuls per video, it looks like an error to anyone reading the log,
# and it puts a URL carrying the viewer's IP address into a terminal people
# paste into bug reports. Silenced here, before Qt initialises its logging.
# An explicit setting from the user is left alone.
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")

from PyQt6.QtCore import (
    QEasingCurve, QLineF, QMimeData, QObject, QParallelAnimationGroup, QPointF,
    QPoint, QPropertyAnimation, QRect, QRectF, QSize, QSizeF, Qt, QTimer,
    QUrl, QThread, pyqtSignal,
)
from PyQt6.QtGui import (
    QBrush, QColor, QConicalGradient, QDragEnterEvent, QDropEvent, QFont,
    QFontDatabase, QIcon, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPolygonF,
    QPen, QPixmap, QRadialGradient, QShortcut,
)
# Video playback for the HUD. Part of PyQt6, so it costs no new dependency —
# but the multimedia plugins are a separate piece of the Qt install and can be
# absent on a stripped-down system, so a failure here disables one feature
# rather than stopping JARVIS from starting.
try:
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PyQt6.QtMultimediaWidgets import QGraphicsVideoItem
    HAVE_VIDEO = True
except Exception as _e:            # noqa: BLE001 - reported, never fatal
    QAudioOutput = QMediaPlayer = QGraphicsVideoItem = None
    HAVE_VIDEO = False
    print(f"[Video] playback unavailable ({_e}) — the HUD will not show video.")

from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QColorDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QMainWindow, QPushButton, QScrollArea, QSizePolicy, QSplitter, QInputDialog,
    QListWidget, QListWidgetItem,
    QGraphicsScene, QGraphicsView,
    QStackedWidget, QTextEdit, QVBoxLayout, QWidget, QProgressBar, QSlider,
)

try:
    from core.avatar import HoloAvatar
except Exception:      # pragma: no cover — HUD must never die over cosmetics
    HoloAvatar = None


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[1]

BASE_DIR   = _base_dir()
CONFIG_DIR = BASE_DIR / "config"
API_FILE   = CONFIG_DIR / "api_keys.json"


def _read_full_config() -> dict:
    """Read config with env/.env secret overlay. Returns {} on any error."""
    try:
        from core.secrets import apply_env_secrets, read_json_config
        return apply_env_secrets(read_json_config())
    except Exception:
        try:
            return json.loads(API_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}


# Product identity shown throughout the interface.
APP_NAME     = "J.A.R.V.I.S."
APP_AUTHOR   = "Guilherme"
APP_VERSION  = "MARK LXI"
APP_PROTOCOL = APP_VERSION.split()[-1]

_DEFAULT_W, _DEFAULT_H = 1100, 720
_MIN_W,     _MIN_H     = 820, 580
_LEFT_W  = 148
_RIGHT_W = 340

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"


class C:
    # Default interface: strict monochrome (black, white and neutral greys).
    BG        = "#000000"
    PANEL     = "#0a0a0a"
    PANEL2    = "#161616"
    BORDER    = "#353535"
    BORDER_B  = "#858585"
    BORDER_A  = "#5b5b5b"
    PRI       = "#ffffff"
    PRI_DIM   = "#b8b8b8"
    PRI_GHO   = "#222222"
    ACC       = "#ececec"
    ACC2      = "#dcdcdc"
    GREEN     = "#f5f5f5"
    GREEN_D   = "#a0a0a0"
    RED       = "#c4c4c4"
    MUTED_C   = "#777777"
    TEXT      = "#f2f2f2"
    TEXT_DIM  = "#888888"
    TEXT_MED  = "#cacaca"
    WHITE     = "#eeeeee"
    DARK      = "#060606"
    BAR_BG    = "#1b1b1b"
    TEXT_GOOD = "#e8e8e8"
    TEXT_INFO = "#a8a8a8"
    TEXT_BAD  = "#696969"


# Every named colour consumed by the interface is exposed in the full palette editor.
_PALETTE_KEYS = (
    "BG", "PANEL", "PANEL2", "BORDER", "BORDER_B", "BORDER_A",
    "PRI", "PRI_DIM", "PRI_GHO", "ACC", "ACC2", "GREEN", "GREEN_D",
    "RED", "MUTED_C", "TEXT", "TEXT_DIM", "TEXT_MED", "WHITE", "DARK",
    "BAR_BG", "TEXT_GOOD", "TEXT_INFO", "TEXT_BAD",
)
_PALETTE_DEFAULTS: dict[str, str] = {k: getattr(C, k) for k in _PALETTE_KEYS}
DEFAULT_UI_PALETTE: dict[str, str] = dict(_PALETTE_DEFAULTS)
DEFAULT_UI_COLOR = _PALETTE_DEFAULTS["PRI"]
THEME_FILE = CONFIG_DIR / "ui_theme.json"
_UI_BASE_COLOR = "#000000"


def get_ui_base_color() -> str:
    return _UI_BASE_COLOR


def set_ui_base_color(value: str) -> bool:
    global _UI_BASE_COLOR
    if not _valid_hex_color(value):
        return False
    _UI_BASE_COLOR = str(value).strip().lower()
    return True


def _valid_hex_color(value: str) -> bool:
    value = str(value or "").strip()
    if len(value) != 7 or not value.startswith("#"):
        return False
    try:
        int(value[1:], 16)
        return True
    except ValueError:
        return False


def apply_ui_palette(palette: dict[str, str]) -> bool:
    """Apply a complete or partial independently-editable UI colour palette."""
    if not isinstance(palette, dict):
        return False
    updated = {}
    for key in _PALETTE_KEYS:
        value = palette.get(key, getattr(C, key))
        if not _valid_hex_color(value):
            return False
        updated[key] = str(value).strip().lower()
    for key, value in updated.items():
        setattr(C, key, value)
    return True


def apply_ui_accent(accent_hex: str) -> bool:
    """Backward-compatible single-colour setter; new UI uses apply_ui_palette."""
    if not _valid_hex_color(accent_hex):
        return False
    palette = current_palette()
    palette["PRI"] = accent_hex.strip().lower()
    return apply_ui_palette(palette)


def current_palette() -> dict[str, str]:
    """Snapshot all independently configurable interface colours."""
    return {key: getattr(C, key) for key in _PALETTE_KEYS}


def load_saved_ui_palette() -> dict[str, str] | None:
    """Read saved palette and master colour from the separate theme file."""
    global _UI_BASE_COLOR
    try:
        data = json.loads(THEME_FILE.read_text(encoding="utf-8"))
        palette = data.get("palette", data) if isinstance(data, dict) else None
        if not isinstance(palette, dict):
            return None
        result = dict(DEFAULT_UI_PALETTE)
        for key in _PALETTE_KEYS:
            if key in palette and _valid_hex_color(palette[key]):
                result[key] = str(palette[key]).strip().lower()
        saved_base = data.get("base_color") if isinstance(data, dict) else None
        if _valid_hex_color(saved_base):
            _UI_BASE_COLOR = str(saved_base).strip().lower()
        elif _valid_hex_color(result.get("BG")):
            # Compatibility with palettes saved before the master colour existed.
            _UI_BASE_COLOR = result["BG"]
        return result
    except Exception:
        return None


def save_ui_palette(palette: dict[str, str], base_color: str | None = None) -> None:
    """Atomically persist all UI roles and the master/base colour."""
    global _UI_BASE_COLOR
    if not isinstance(palette, dict) or any(
        key not in palette or not _valid_hex_color(palette[key])
        for key in _PALETTE_KEYS
    ):
        raise ValueError("Paleta de cores inválida ou incompleta")
    resolved_base = base_color or _UI_BASE_COLOR
    if not _valid_hex_color(resolved_base):
        raise ValueError("Cor principal inválida")
    resolved_base = str(resolved_base).strip().lower()
    THEME_FILE.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": 2,
        "base_color": resolved_base,
        "palette": {
            key: str(palette[key]).strip().lower() for key in _PALETTE_KEYS
        },
    }
    temp = THEME_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(THEME_FILE)
    _UI_BASE_COLOR = resolved_base


def retheme_all_widgets(old: dict[str, str], new: dict[str, str]) -> None:
    """Replace old palette values in live widget stylesheets and repaint custom widgets."""
    mapping: dict[str, str] = {}
    ambiguous: set[str] = set()
    for key in _PALETTE_KEYS:
        before = str(old.get(key, "")).lower()
        after = str(new.get(key, before)).lower()
        if not before or before == after:
            continue
        if before in mapping and mapping[before] != after:
            ambiguous.add(before)
        else:
            mapping[before] = after
    # Same source hex may serve several semantic roles. Rebuild on next launch is
    # exact; for the live preview choose the first stable mapping for that value.
    for value in ambiguous:
        mapping.pop(value, None)
    if not mapping:
        return
    app = QApplication.instance()
    if app is None:
        return
    painted = {"HudCanvas", "MetricBar", "HueWheel", "PaletteColorTower", "_DropCanvas"}
    color_pattern = re.compile(
        "|".join(re.escape(color) for color in sorted(mapping, key=len, reverse=True)),
        re.IGNORECASE,
    )
    for widget in app.allWidgets():
        try:
            stylesheet = widget.styleSheet()
            changed = False
            if stylesheet:
                revised = color_pattern.sub(
                    lambda match: mapping[match.group(0).lower()], stylesheet)
                if revised != stylesheet:
                    widget.setStyleSheet(revised)
                    changed = True
            if widget.__class__.__name__ == "MetricBar":
                widget._color = mapping.get(str(widget._color).lower(), new.get("PRI", C.PRI))
                changed = True
            if changed or (widget.isVisible() and widget.__class__.__name__ in painted):
                widget.update()
        except Exception:
            pass

def qcol(h: str, a: int = 255) -> QColor:
    c = QColor(h); c.setAlpha(a); return c


def _sphere_xyz(lat: float, lon: float) -> tuple[float, float, float]:
    cl = math.cos(lat)
    return cl * math.sin(lon), math.sin(lat), cl * math.cos(lon)


@lru_cache(maxsize=1)
def _globe_static_geometry():
    """Build denser JARVIS-style sphere geometry (shell + circuits + dust)
    once. Tuned for the warm amber Arc-Reactor look from the films."""
    shell = []
    # More latitude bands for denser wireframe silhouette
    latitudes = (-1.32, -1.05, -0.78, -0.52, -0.28, -0.10,
                 0.10, 0.28, 0.52, 0.78, 1.05, 1.32)
    for lat in latitudes:
        previous = None
        for step in range(121):
            current = _sphere_xyz(lat, math.tau * step / 120)
            if previous is not None and step % 2 == 0:
                shell.append((previous, current))
            previous = current
    for meridian in range(24):
        lon = math.tau * meridian / 24
        previous = None
        for step in range(49):
            current = _sphere_xyz(-1.48 + 2.96 * step / 48, lon)
            if previous is not None and (step + meridian) % 2 != 0:
                shell.append((previous, current))
            previous = current

    rng = random.Random(7319)
    circuits = []
    for _ in range(520):  # denser circuit topology
        lat = math.asin(rng.uniform(-0.96, 0.96))
        lon = rng.random() * math.tau
        scan_phase = lat * 11 + lon * 2.4
        vertices = [_sphere_xyz(lat, lon)]
        steps = rng.randint(3, 8)
        direction = rng.choice((-1.0, 1.0))
        turn = rng.choice((-1.0, 1.0))
        for step in range(steps):
            length = rng.uniform(0.018, 0.095)
            if step % 2 == 0:
                lon += direction * length / max(0.22, math.cos(lat))
            else:
                lat = max(-1.50, min(1.50, lat + turn * length))
            vertices.append(_sphere_xyz(lat, lon))
        mark_size = 1.35 if rng.random() < 0.38 else 0.75
        circuits.append((tuple(vertices), rng.choice((0.55, 0.75, 0.95, 1.15)),
                         scan_phase, rng.random() < 0.48, mark_size,
                         rng.random() < 0.22))

    dust_count = 780
    golden_angle = math.pi * (3.0 - math.sqrt(5.0))
    dust = tuple(
        (_sphere_xyz(math.asin(1.0 - 2.0 * (i + 0.5) / dust_count),
                     i * golden_angle), i, i * 2.39, i % 9 == 0)
        for i in range(dust_count)
    )
    return tuple(shell), tuple(circuits), dust


# ── Windows GPU via NVML DLL (no subprocess, no console window) ──────────────
_nvml_lib: object = None   # cached ctypes DLL
_nvml_ok:  object = None   # None=untested, True=works, False=unavailable


@lru_cache(maxsize=1)
def _particle_sphere_points(n: int = 2400):
    """Fibonacci-sphere point cloud (same layout as jarvis-main web UI)."""
    pts = []
    golden = 2.399963229728653  # golden angle
    for i in range(n):
        y = 1.0 - (i / (n - 1)) * 2.0
        r = math.sqrt(max(0.0, 1.0 - y * y))
        th = i * golden
        phase = (i * 0.6180339887) % (math.pi * 2)  # deterministic "random" phase
        pts.append((math.cos(th) * r, y, math.sin(th) * r, phase))
    return tuple(pts)



def _nvml_gpu_windows() -> float:
    """Return NVIDIA GPU utilisation % using nvml.dll directly — zero subprocess."""
    global _nvml_lib, _nvml_ok
    if _nvml_ok is False:
        return -1.0
    try:
        import ctypes

        class _Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        if _nvml_lib is None:
            for dll_name in ("nvml", r"C:\Windows\System32\nvml.dll"):
                try:
                    lib = ctypes.WinDLL(dll_name)
                    lib.nvmlInit_v2()
                    _nvml_lib = lib
                    break
                except Exception:
                    continue

        if _nvml_lib is None:
            import pynvml  # type: ignore
            pynvml.nvmlInit()
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            _nvml_ok = True
            return float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)

        dev = ctypes.c_void_p()
        _nvml_lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        util = _Util()
        _nvml_lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(util))
        _nvml_ok = True
        return float(util.gpu)
    except Exception:
        _nvml_ok = False
        return -1.0


class _SysMetrics:
    def __init__(self):
        self.cpu  = 0.0
        self.mem  = 0.0
        self.net  = 0.0   
        self.gpu  = -1.0  
        self.tmp  = -1.0  
        self.proc_count = 0
        self.boot_time = 0.0
        self._lock = threading.Lock()
        self._last_net = psutil.net_io_counters()
        self._last_net_t = time.time()
        self._running = True
        # Probe caches — GPU (NVML) and temperature (WMI) are the expensive
        # queries; initialise their handles once and reuse them instead of
        # rebuilding a connection on every poll.
        self._slow_tick = 0            # gpu/temp refreshed every 3rd cycle
        self._pynvml    = None         # cached pynvml module + device handle
        self._pynvml_h  = None
        self._pynvml_ok = None         # None=untested, False=unavailable here
        self._nv_unix   = None         # cached (lib, dev) for Linux/macOS NVML
        self._wmi_conn  = None         # cached WMI connection (creating one is slow)
        self._wmi_ok    = None         # None=untested, False=unavailable here
        t = threading.Thread(target=self._loop, daemon=True)
        t.start()

    def _loop(self):
        while self._running:
            try:
                self._update()
            except Exception:
                pass
            time.sleep(2.0)

    def _update(self):
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory().percent
        try:
            proc_count = len(psutil.pids())
        except Exception:
            proc_count = -1
        if not self.boot_time:
            try:
                self.boot_time = psutil.boot_time()
            except Exception:
                self.boot_time = 0.0

        nc  = psutil.net_io_counters()
        now = time.time()
        dt  = now - self._last_net_t
        if dt > 0:
            sent = (nc.bytes_sent - self._last_net.bytes_sent) / dt
            recv = (nc.bytes_recv - self._last_net.bytes_recv) / dt
            net  = (sent + recv) / (1024 * 1024)
        else:
            net = 0.0
        self._last_net   = nc
        self._last_net_t = now

        # GPU and temperature change slowly and are the most expensive probes
        # (NVML / WMI) — refresh them every 3rd cycle (~6 s) instead of every
        # cycle, reusing the previous reading in between.
        self._slow_tick = (self._slow_tick + 1) % 3
        if self._slow_tick == 1:
            gpu = self._get_gpu()
            tmp = self._get_temp()
        else:
            gpu = self.gpu
            tmp = self.tmp

        with self._lock:
            self.cpu = cpu
            self.mem = mem
            self.net = net
            self.gpu = gpu
            self.tmp = tmp
            self.proc_count = proc_count

    def _get_gpu(self) -> float:
        # pynvml — subprocess-free; initialise once and reuse the handle.
        # Re-initialising NVML on every poll is slow, so cache it and stop
        # retrying pynvml entirely once it proves unavailable here.
        if self._pynvml_ok is not False:
            try:
                if self._pynvml_h is None:
                    import pynvml  # type: ignore
                    pynvml.nvmlInit()
                    self._pynvml    = pynvml
                    self._pynvml_h  = pynvml.nvmlDeviceGetHandleByIndex(0)
                    self._pynvml_ok = True
                return float(self._pynvml.nvmlDeviceGetUtilizationRates(self._pynvml_h).gpu)
            except Exception:
                self._pynvml_ok = False

        # Windows: nvml.dll via ctypes (already cached in _nvml_gpu_windows)
        if _OS == "Windows":
            return _nvml_gpu_windows()

        # Linux / macOS: libnvidia-ml shared lib via ctypes — init once, reuse
        try:
            import ctypes

            class _Util(ctypes.Structure):
                _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

            if self._nv_unix is None:
                _lib = "libnvidia-ml.so.1" if _OS == "Linux" else "libnvidia-ml.dylib"
                nv = ctypes.CDLL(_lib)
                nv.nvmlInit_v2()
                dev = ctypes.c_void_p()
                nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
                self._nv_unix = (nv, dev)

            nv, dev = self._nv_unix
            u = _Util()
            nv.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
            return float(u.gpu)
        except Exception:
            pass

        return -1.0   # N/A — zero subprocess on all platforms

    def _get_temp(self) -> float:
        # psutil — works on Linux; occasionally Windows with driver support
        try:
            temps = psutil.sensors_temperatures()
            for name in ["coretemp", "k10temp", "cpu_thermal", "acpitz",
                         "cpu-thermal", "zenpower", "it8688"]:
                if name in temps and temps[name]:
                    return temps[name][0].current
            for entries in temps.values():
                if entries:
                    return entries[0].current
        except Exception:
            pass

        # Windows: wmi module (pure Python COM, zero subprocess). Reuse a single
        # connection — building a fresh wmi.WMI() on every poll spins up a COM
        # connection each time and is very slow. Give up after one failure.
        if _OS == "Windows" and self._wmi_ok is not False:
            try:
                if self._wmi_conn is None:
                    import wmi  # type: ignore
                    self._wmi_conn = wmi.WMI(namespace="root/wmi")
                tz = self._wmi_conn.MSAcpi_ThermalZoneTemperature()
                if tz:
                    return (tz[0].CurrentTemperature / 10.0) - 273.15
            except Exception:
                self._wmi_ok   = False
                self._wmi_conn = None

        return -1.0   # N/A — zero subprocess on all platforms

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "cpu": self.cpu,
                "mem": self.mem,
                "net": self.net,
                "gpu": self.gpu,
                "tmp": self.tmp,
                "proc": self.proc_count,
                "boot": self.boot_time,
            }


_metrics = _SysMetrics()

class HudCanvas(QWidget):
    def __init__(self, face_path: str, assistant_name: str = "J.A.R.V.I.S.", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMinimumSize(300, 300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self.muted    = False
        self.speaking = False
        self.state    = "INITIALISING"
        self._assistant_name = assistant_name

        # The animated face is one selectable centrepiece. The theme-colored
        # globe and reactor can still render if the face mesh is unavailable.
        self._avatar = None
        if HoloAvatar is not None:
            try:
                self._avatar = HoloAvatar()
            except Exception:
                self._avatar = None

        # Which centrepiece to draw. Read once here and changed live by the
        # settings toggle; the avatar object is kept either way so switching
        # back is instant and costs no reload.
        try:
            from memory.config_manager import get_hud_style
            self.hud_style = get_hud_style()
        except Exception:
            self.hud_style = "particles"
        self._core_phase = 0.0
        self._globe_static = _globe_static_geometry()
        self._particle_pts = _particle_sphere_points(2800)
        self._particle_rot = 0.0
        self._particle_vel = 0.0024
        self._minimal_fill = False

        self._tick       = 0
        self._scale      = 1.0
        self._tgt_scale  = 1.0
        self._halo       = 55.0
        self._tgt_halo   = 55.0
        self._last_t     = time.time()
        self._step_t     = time.time()
        self._blink      = True
        self._blink_tick = 0

        # Rescaled-face cache: the smooth rescale is expensive, so we keep the
        # last result and only rebuild it when the (quantised) size changes.

        # Static grid-dot layer, pre-rendered once per size/theme into a pixmap
        # so paintEvent blits it in one call instead of thousands of drawPoint()s.
        self._grid_cache: QPixmap | None = None
        self._grid_key = None
        # Repaint throttle counter (idle frames drop to ~20 Hz — see _step()).
        self._paint_tick = 0

        # Live audio reactivity: _live_amp is written from the audio threads
        # (0.0–1.0), _amp_disp is the smoothed value the paint code reads.
        self._live_amp  = 0.0
        self._amp_disp  = 0.0
        # (frames, start_time, hop) posted by the playback thread — see
        # push_visemes(). None means "no schedule; use the plain level".
        self._visemes = None
        self._vis_i = None        # first schedule frame not yet handed to the mouth
        self._base_scale = 1.0    # slow "breathing" target; amp is added per-frame
        self._base_halo  = 55.0

        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._step)
        self._tmr.start(16)

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        """Ask the avatar to look somewhere for a moment (see HoloAvatar.glance)."""
        try:
            if self._avatar is not None:
                self._avatar.glance(dx, dy, hold)
        except Exception:
            pass

    def push_visemes(self, frames, hop: float, at: float) -> None:
        """Thread-safe: hand over a schedule of (level, openness, width) frames.

        The playback thread writes up to 200 ms of audio in one go, so a single
        averaged level would only move the mouth five times a second — enough to
        flap, nowhere near enough to articulate. It instead posts the whole
        slice's worth of 20 ms frames here and `_step()` plays them out against
        the wall clock, in step with the audio going to the speakers.

        `at` is the wall-clock time this batch will *begin to sound*, which the
        caller tracks as a playback cursor. It is not the time of the call, and
        the difference is the whole point: `stream.write` returns once the buffer
        accepts the samples, so consecutive batches are handed over far faster
        than they play. Anchoring each one to "now" made every batch start while
        its predecessor was still sounding, so each schedule replaced the last
        after a couple of frames and the mouth only ever played the opening
        instant of every 200 ms — the reason it did not match the words.

        Successive batches are therefore *appended* into one continuous
        timeline, not swapped in. A paragraph is one schedule; the mouth stops
        falling into a gap at every chunk boundary and having to climb back out.
        """
        try:
            if not frames:
                return
            hop = max(1e-3, float(hop))
            at = float(at)
            new = list(frames)
            cur = self._visemes
            if cur is not None:
                old, t0, ohop = cur
                if abs(ohop - hop) < 1e-6:
                    # Where in the existing timeline does this batch land?
                    i = int(round((at - t0) / hop))
                    if 0 <= i <= len(old) + 1:
                        # Continues (or slightly overlaps) what is already
                        # queued: extend rather than restart. Drop whatever has
                        # already been played so the list cannot grow without
                        # bound over a long reply.
                        merged = old[:i] + new
                        played = int((time.time() - t0) / hop) - 2
                        if played > 60:
                            merged = merged[played:]
                            t0 += played * hop
                            if self._vis_i is not None:
                                self._vis_i = max(0, self._vis_i - played)
                        self._visemes = (merged, t0, hop)
                        return
            self._visemes = (new, at, hop)
            self._vis_i = None
        except Exception:
            pass

    def set_audio_level(self, level: float) -> None:
        """Thread-safe entry point for the audio threads. Stores the louder of
        the incoming level and the current value so brief gaps between chunks
        don't make the waveform stutter; _step() decays it back down."""
        try:
            lv = float(level)
        except (TypeError, ValueError):
            return
        if lv < 0.0:
            lv = 0.0
        elif lv > 1.0:
            lv = 1.0
        if lv > self._live_amp:
            self._live_amp = lv

    def _make_grid(self, W: int, H: int) -> QPixmap:
        """Pre-render the static grid-dot background into a transparent pixmap so
        paintEvent can blit it once per frame instead of running a nested
        drawPoint() loop across the whole widget every 16 ms."""
        pm = QPixmap(max(1, W), max(1, H))
        pm.fill(Qt.GlobalColor.transparent)
        gp = QPainter(pm)
        gp.setPen(QPen(qcol(C.PRI_GHO), 1))
        for x in range(0, W, 48):
            for y in range(0, H, 48):
                gp.drawPoint(x, y)
        gp.end()
        return pm

    def _step(self):
        self._tick += 1
        now = time.time()

        # ── Live audio reactivity ────────────────────────────────────────────
        # A viseme schedule, if one is playing, gives both the level and the
        # mouth shape for this exact instant; otherwise fall back to the peak
        # level the audio threads pushed in.
        v_open = v_wide = v_level = None
        v_seq = None
        sched = self._visemes
        if sched is not None:
            frames, t0, hop = sched
            i = int((now - t0) / hop)
            if 0 <= i < len(frames):
                # Hand over *every* frame since the last tick, not just the one
                # under the cursor. This timer runs at 60 Hz but the paint is
                # throttled and the machine may be busy, so a tick can span two
                # or three 20 ms frames — and a consonant closure is only two
                # frames long. Sampling one and discarding the rest is how the
                # closures between words went missing.
                j = self._vis_i if self._vis_i is not None else i
                v_seq = frames[max(0, j):i + 1]
                self._vis_i = max(j, i + 1)
                v_level, v_open, v_wide = frames[i]
                if v_seq:
                    peak = max(f[0] for f in v_seq)
                    if peak > self._live_amp:
                        self._live_amp = peak
            elif i >= len(frames):
                self._visemes = None        # schedule spent
                self._vis_i = None

        # Audio threads push peaks into _live_amp; decay it toward silence so
        # gaps between chunks fade out instead of freezing, then smooth it.
        self._live_amp *= 0.86
        self._amp_disp += (self._live_amp - self._amp_disp) * 0.45
        amp = self._amp_disp

        # The avatar animates off the very same smoothed level the waveform
        # uses — one audio source, so the mouth can never drift out of sync.
        dt = now - self._step_t
        self._step_t = now
        # State-driven phase speed so the hologram "breathes" differently:
        # LISTENING = calm scan, SPEAKING = voice-locked energy, THINKING =
        # accelerated search, MUTED = almost frozen.
        if self.muted:
            _phase_rate = 0.18
        elif self.speaking:
            _phase_rate = 0.95 + self._amp_disp * 0.85
        elif self.state in ("THINKING", "PROCESSING"):
            _phase_rate = 1.55
        elif self.state == "LISTENING":
            _phase_rate = 0.42
        else:
            _phase_rate = 0.55
        self._core_phase += min(0.14, max(0.0, dt * _phase_rate))

        if self._avatar is not None and self.hud_style == "face":
            self._avatar.step(dt, amp, speaking=self.speaking,
                              muted=self.muted, state=self.state,
                              v_open=v_open, v_wide=v_wide or 0.0,
                              v_level=v_level, v_seq=v_seq,
                              v_hop=(sched[2] if sched is not None else 0.02))
        else:
            # Fallback core: slow "breathing" base target, lifted by the level.
            if now - self._last_t > (0.12 if self.speaking else 0.5):
                if self.speaking:
                    self._base_scale = 1.03
                    self._base_halo  = 122.0
                elif self.muted:
                    self._base_scale = random.uniform(0.998, 1.002)
                    self._base_halo  = random.uniform(15, 28)
                else:
                    self._base_scale = random.uniform(1.001, 1.008)
                    self._base_halo  = random.uniform(48, 68)
                self._last_t = now

            if self.muted:
                self._tgt_scale, self._tgt_halo = self._base_scale, self._base_halo
            elif self.speaking:
                self._tgt_scale = self._base_scale + amp * 0.13
                self._tgt_halo  = self._base_halo  + amp * 95.0
            else:
                self._tgt_scale = self._base_scale + amp * 0.06
                self._tgt_halo  = self._base_halo  + amp * 75.0

            sp = 0.38 if self.speaking else (0.30 if amp > 0.02 else 0.15)
            self._scale += (self._tgt_scale - self._scale) * sp
            self._halo  += (self._tgt_halo  - self._halo)  * sp

        self._blink_tick += 1
        if self._blink_tick >= 38:
            self._blink = not self._blink
            self._blink_tick = 0
            _blinked = True
        else:
            _blinked = False

        # Repaint throttling — advancing the animation state above is cheap at
        # 60 Hz, but the paint is heavy. Active (speaking, audio, thinking) runs
        # at ~30 Hz, which is the frame rate animation has used for talking
        # characters forever and is indistinguishable here; idle drops to ~20 Hz
        # so a sleeping HUD stops pinning a CPU core. The visuals stay smooth
        # either way because the animation state keeps stepping at 60 Hz.
        self._paint_tick = (self._paint_tick + 1) % 6
        active = (self.speaking or amp > 0.02
                  or self.state in ("THINKING", "PROCESSING"))
        if _blinked or (self._paint_tick % 2 == 0 if active
                        else self._paint_tick % 3 == 0):
            # Nothing is on screen when the window is hidden or minimised, so
            # rendering the avatar into it is pure waste — and this app is meant
            # to sit running all day. The animation state above keeps stepping,
            # so it picks up mid-motion instead of snapping when you come back.
            if self._on_screen():
                self.update()

    def _on_screen(self) -> bool:
        """True only when this canvas can actually be seen by the user."""
        try:
            if not self.isVisible():
                return False
            win = self.window()
            return not (win.isMinimized() or win.isHidden())
        except Exception:
            return True      # never let a visibility check stop the HUD drawing

    def _paint_projection_stage(self, p: QPainter, cx: float, top: float,
                                radius: float, height: float) -> None:
        """Frame the face as a projected hologram without obscuring it."""
        if radius <= 2:
            return
        primary = qcol(C.PRI)
        glow = min(1.0, self._amp_disp * 1.8 + (0.12 if self.speaking else 0.0))
        phase = self._core_phase
        bottom = top + height

        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)

        # A narrow column of blue light makes the head feel projected into the
        # interface instead of pasted on top of the grid.
        beam = QLinearGradient(cx, top, cx, bottom)
        beam.setColorAt(0.0, qcol(C.PRI, 3))
        beam.setColorAt(0.45, qcol(C.PRI, 13 + int(glow * 10)))
        beam.setColorAt(0.82, qcol(C.PRI, 8))
        beam.setColorAt(1.0, qcol(C.PRI, 0))
        p.fillRect(QRectF(cx - radius * 1.18, top, radius * 2.36, height), beam)

        # Fine scan bands, clipped to the projection column. They are faint at
        # rest and brighten slightly with speech, keeping the face readable.
        p.save()
        p.setClipRect(QRectF(cx - radius * 1.05, top, radius * 2.10, height))
        p.setPen(QPen(qcol(C.PRI, 9 + int(glow * 10)), 1))
        for y in range(int(top), int(bottom), 5):
            p.drawLine(int(cx - radius * 1.05), y, int(cx + radius * 1.05), y)
        sweep_y = top + ((phase * 0.42) % 1.0) * height
        p.setPen(QPen(qcol(C.PRI, 34 + int(glow * 35)), 1.2))
        p.drawLine(QLineF(cx - radius * 1.05, sweep_y,
                          cx + radius * 1.05, sweep_y))
        p.restore()

        # Sparse segmented rings and side brackets establish a projection
        # volume while leaving the actual portrait as the visual focus.
        ring_r = radius * 1.10
        ring_box = QRectF(cx - ring_r, top + height * 0.50 - ring_r,
                          ring_r * 2, ring_r * 2)
        p.setPen(QPen(qcol(C.PRI, 30), 1))
        p.drawArc(ring_box, int((phase * 7 % 360) * 16), 112 * 16)
        p.setPen(QPen(qcol(C.PRI, 17), 1))
        p.drawArc(ring_box.adjusted(7, 7, -7, -7),
                  int((-phase * 5 % 360) * 16), 76 * 16)

        bracket_y = top + height * 0.48
        for side in (-1, 1):
            x = cx + side * radius * 1.22
            inward = -side
            p.setPen(QPen(qcol(C.PRI, 64), 1.3))
            p.drawLine(QLineF(x, bracket_y - 20, x, bracket_y + 20))
            p.drawLine(QLineF(x, bracket_y - 20, x + inward * 10, bracket_y - 20))
            p.drawLine(QLineF(x, bracket_y + 20, x + inward * 10, bracket_y + 20))
            p.setPen(QPen(qcol(C.PRI, 36), 1))
            p.drawLine(QLineF(x, bracket_y, x + inward * 22, bracket_y))

        # A compact emitter disc beneath the neck gives the projection a clear
        # origin; its motion follows the same phase as the HUD rings.
        emitter_y = bottom - radius * 0.05
        p.setPen(QPen(qcol(C.PRI, 58), 1.2))
        p.drawEllipse(QRectF(cx - radius * 0.56, emitter_y - radius * 0.075,
                             radius * 1.12, radius * 0.15))
        p.setPen(QPen(qcol(C.PRI, 25), 1))
        p.drawEllipse(QRectF(cx - radius * 0.78, emitter_y - radius * 0.11,
                             radius * 1.56, radius * 0.22))
        p.setPen(QPen(qcol(C.PRI, 43), 1))
        p.drawLine(QLineF(cx - radius * 0.43, emitter_y,
                          cx + radius * 0.43, emitter_y))
        p.restore()

    def _paint_hologram_globe(self, p: QPainter, cx: float, cy: float,
                              r: float) -> None:
        """JARVIS / Arc-Reactor style holographic sphere.

        Dense wireframe shell, circuit traces, orbiting dust, multi-layered
        rotating rings and a bright white-hot core with radial energy spokes.
        Visual behaviour changes with state:

          LISTENING  — calm slow scan, soft green-tinted pulse, gentle rays
          SPEAKING   — voice-locked energy, long bright spokes, hot core
          THINKING   — fast multi-axis search, dense scan lines, restless dust
          MUTED      — dim, almost frozen, muted palette
        """
        if r <= 2:
            return
        wire = QColor(C.PRI)
        highlight = QColor(C.PRI).lighter(185)
        core_white = QColor(C.WHITE)
        phase = self._core_phase
        amp = self._amp_disp
        idle_pulse = 0.5 + 0.5 * math.sin(phase * 1.65)

        muted = self.muted
        speaking = self.speaking and not muted
        thinking = (not muted) and self.state in ("THINKING", "PROCESSING")
        listening = (not muted) and self.state == "LISTENING" and not speaking

        # ── per-state energy / motion profile ──────────────────────────────
        if muted:
            energy = 0.08 + idle_pulse * 0.03
            yaw_rate, pitch_amp = 0.12, 0.04
            accent = QColor(C.MUTED_C)
            spoke_boost, dust_boost, ring_spin = 0.35, 0.4, 0.25
            atm_scale = 1.15
        elif speaking:
            energy = min(1.0, 0.22 + idle_pulse * 0.08 + amp * 2.1)
            yaw_rate, pitch_amp = 0.55, 0.18
            accent = QColor(C.ACC)
            spoke_boost, dust_boost, ring_spin = 1.35, 1.4, 1.15
            atm_scale = 1.48
        elif thinking:
            energy = min(1.0, 0.28 + idle_pulse * 0.14 + amp * 0.6)
            yaw_rate, pitch_amp = 0.92, 0.26
            accent = QColor(C.ACC2)
            spoke_boost, dust_boost, ring_spin = 1.10, 1.6, 1.55
            atm_scale = 1.42
        elif listening:
            energy = min(1.0, 0.10 + idle_pulse * 0.09 + amp * 0.9)
            yaw_rate, pitch_amp = 0.28, 0.10
            accent = QColor(C.GREEN)
            spoke_boost, dust_boost, ring_spin = 0.75, 0.85, 0.55
            atm_scale = 1.28
        else:
            energy = min(1.0, 0.12 + idle_pulse * 0.07 + amp * 0.5)
            yaw_rate, pitch_amp = 0.38, 0.14
            accent = wire
            spoke_boost, dust_boost, ring_spin = 0.90, 1.0, 0.85
            atm_scale = 1.32

        yaw = phase * yaw_rate
        pitch = pitch_amp * math.sin(phase * 0.31)

        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Outer atmospheric bloom — stronger when speaking / thinking
        atmosphere = QRadialGradient(cx, cy, r * atm_scale)
        atm0 = 28 + int(energy * 48) if not muted else 12
        atm1 = 16 + int(energy * 22) if not muted else 6
        atmosphere.setColorAt(0.0, qcol(wire.name(), atm0))
        atmosphere.setColorAt(0.35, qcol(wire.name(), atm1))
        atmosphere.setColorAt(0.72, qcol(wire.name(), 6 + int(energy * 8)))
        atmosphere.setColorAt(1.0, qcol(wire.name(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(atmosphere))
        p.drawEllipse(QRectF(cx - r * atm_scale, cy - r * atm_scale,
                             r * atm_scale * 2, r * atm_scale * 2))
        p.setBrush(Qt.BrushStyle.NoBrush)

        ca, sa = math.cos(yaw), math.sin(yaw)
        cp, sp = math.cos(pitch), math.sin(pitch)

        def project_xyz(vertex: tuple[float, float, float]):
            x, y, z = vertex
            xr = x * ca + z * sa
            zr = -x * sa + z * ca
            yr = y * cp - zr * sp
            depth = y * sp + zr * cp
            perspective = 3.15 / (3.15 - depth * 0.24)
            return QPointF(cx + xr * r * perspective,
                           cy - yr * r * perspective), depth

        shell, circuits, dust = self._globe_static

        # ── shell wireframe (back then front) ──────────────────────────────
        shell_back, shell_front = [], []
        for start, end in shell:
            point, depth = project_xyz(start)
            next_point, next_depth = project_xyz(end)
            bucket = shell_front if depth + next_depth > -0.10 else shell_back
            bucket.append(QLineF(point, next_point))
        back_a = 18 if muted else 32
        front_a = 40 + int(energy * 18) if muted else 88 + int(energy * 28)
        p.setPen(QPen(qcol(wire.name(), back_a), 0.65))
        p.drawLines(shell_back)
        p.setPen(QPen(qcol(wire.name(), front_a), 0.95))
        p.drawLines(shell_front)

        # ── circuit traces with glowing nodes ──────────────────────────────
        # THINKING: faster scan pulse. LISTENING: softer nodes. SPEAKING: bright.
        scan_speed = 3.4 if thinking else (2.6 if speaking else 1.7)
        for vertices, width, scan_phase, has_mark, mark, bright_mark in circuits:
            projected = [project_xyz(vertex) for vertex in vertices]
            avg_depth = sum(d for _, d in projected) / len(projected)
            scan = 0.5 + 0.5 * math.sin(phase * scan_speed + scan_phase)
            base_a = 14 if muted else 28
            alpha = int(base_a + max(0.0, avg_depth + 0.28) * 90 + scan * (55 if thinking else 40))
            if muted:
                alpha = min(alpha, 70)
            p.setPen(QPen(qcol(wire.name(), alpha), width))
            p.drawPolyline(QPolygonF([pt for pt, _ in projected]))
            pt, depth = projected[-1]
            if has_mark and depth > -0.08 and not muted:
                # Accent colour on bright marks while speaking / listening
                if bright_mark and (speaking or listening):
                    mark_color = accent.name()
                elif bright_mark:
                    mark_color = highlight.name()
                else:
                    mark_color = wire.name()
                p.setBrush(QBrush(qcol(mark_color, min(245, alpha + 50))))
                p.drawEllipse(QRectF(pt.x() - mark * 0.55, pt.y() - mark * 0.55,
                                     mark * 1.1, mark * 1.1))
                p.setBrush(Qt.BrushStyle.NoBrush)

        # ── outer contour ticks (broken ring silhouette) ───────────────────
        tick_n = 90 if muted else 110
        for i in range(tick_n):
            a = math.tau * i / tick_n
            if i % 4 == 2:
                continue
            wobble = 1.0 + 0.028 * math.sin(i * 11.3 + phase * 0.45)
            inner = r * (0.958 * wobble)
            outer = r * (1.012 * wobble)
            ta = (28 + (i % 6) * 6) if muted else (52 + (i % 6) * 10)
            p.setPen(QPen(qcol(wire.name(), ta), 0.95))
            p.drawLine(QLineF(cx + math.cos(a) * inner,
                              cy + math.sin(a) * inner,
                              cx + math.cos(a) * outer,
                              cy + math.sin(a) * outer))

        # ── nested elliptical construction rings (movie-style) ─────────────
        # ring_spin scales rotation rate per state
        ring_defs = (
            (1.12,  phase * 6.5 * ring_spin +  8, 0.155, 98, 1.15),
            (1.00, -phase * 4.8 * ring_spin + 52, 0.210, 78, 1.00),
            (0.86,  phase * 8.2 * ring_spin + 19, 0.130, 88, 1.05),
            (0.72, -phase * 9.5 * ring_spin + 37, 0.095, 72, 0.95),
            (0.55,  phase *12.0 * ring_spin +  3, 0.070, 82, 1.00),
            (0.38, -phase *14.5 * ring_spin + 61, 0.048, 70, 0.90),
        )
        for scale, angle, height, alpha, width in ring_defs:
            p.save()
            p.translate(cx, cy)
            p.rotate(angle)
            ra = (alpha // 2) if muted else (alpha + int(energy * 18))
            p.setPen(QPen(qcol(wire.name(), ra), width))
            p.drawEllipse(QRectF(-r * scale, -r * height,
                                 r * scale * 2, r * height * 2))
            p.restore()

        # THINKING: extra fast inner scan rings (searching feel)
        if thinking:
            for i in range(4):
                p.save()
                p.translate(cx, cy)
                p.rotate(phase * (18 + i * 7) + i * 40)
                p.setPen(QPen(qcol(accent.name(), 55 + i * 12), 0.7))
                s = 0.22 + i * 0.07
                p.drawEllipse(QRectF(-r * s, -r * s * 0.35,
                                     r * s * 2, r * s * 0.7))
                p.restore()

        # ── floating dust / energy particles ───────────────────────────────
        dust_ca, dust_sa = math.cos(yaw * 0.22), math.sin(yaw * 0.22)
        p.setPen(Qt.PenStyle.NoPen)
        dust_thresh = 0.92 if muted else (0.70 if thinking else 0.78)
        for vertex, i, shimmer_phase, bright_particle in dust:
            x, y, z = vertex
            drifted = (x * dust_ca + z * dust_sa, y,
                       -x * dust_sa + z * dust_ca)
            point, depth = project_xyz(drifted)
            shimmer = 0.5 + 0.5 * math.sin(phase * 2.9 + shimmer_phase)
            if depth > -0.32 and (i % 2 == 0 or shimmer > dust_thresh):
                radius = (0.40 + shimmer * (2.0 if bright_particle else 0.9)) * dust_boost
                alpha = int((40 if muted else 55) + max(0.0, depth) * 125 + shimmer * 55)
                if muted:
                    alpha = min(alpha, 90)
                col = accent.name() if (bright_particle and (speaking or listening)) else (
                    highlight.name() if bright_particle else wire.name())
                p.setBrush(QBrush(qcol(col, alpha)))
                p.drawEllipse(point, radius, radius)

        # ── deep inner bloom ───────────────────────────────────────────────
        bloom_r = r * (0.68 if speaking else 0.62)
        deep_bloom = QRadialGradient(cx, cy, bloom_r)
        b0 = 30 + int(energy * 25) if muted else 55 + int(energy * 40)
        deep_bloom.setColorAt(0.0, qcol(wire.name(), b0))
        deep_bloom.setColorAt(0.30, qcol(wire.name(), 20 + int(energy * 22)))
        deep_bloom.setColorAt(0.70, qcol(wire.name(), 8 + int(energy * 10)))
        deep_bloom.setColorAt(1.0, qcol(wire.name(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(deep_bloom))
        p.drawEllipse(QRectF(cx - bloom_r, cy - bloom_r,
                             bloom_r * 2, bloom_r * 2))
        p.setBrush(Qt.BrushStyle.NoBrush)

        # ── Arc-Reactor style concentric filaments ─────────────────────────
        fil_n = 10 if muted else 16
        fil_speed = 14.0 if thinking else (11.0 if speaking else 9.5)
        for i in range(fil_n):
            p.save()
            p.translate(cx, cy)
            p.rotate(phase * fil_speed + i * (360.0 / max(1, fil_n)))
            fa = 40 + int(energy * 30) if muted else 85 + int(energy * 65)
            # Use accent colour on filaments while speaking / listening
            fcol = accent.name() if (speaking or listening) and i % 3 == 0 else highlight.name()
            p.setPen(QPen(qcol(fcol, fa), 0.9))
            p.drawEllipse(QRectF(-r * (0.048 + i * 0.0038),
                                 -r * (0.014 + i * 0.0016),
                                 r * (0.096 + i * 0.0076),
                                 r * (0.028 + i * 0.0032)))
            p.restore()

        # ── long radial energy spokes (signature of the film holograms) ────
        # Length & brightness scaled by spoke_boost (SPEAKING = long & hot)
        spoke_count = 24 if muted else 36
        for i in range(spoke_count):
            a = math.tau * i / spoke_count + phase * 0.09
            base_len = (0.10 if muted else 0.18) + (0.14 if i % 3 == 0 else 0.06)
            length = r * (base_len + 0.09 * math.sin(i * 4.7 + phase * 1.4)
                          + energy * 0.06) * spoke_boost
            start_r = r * (0.04 + energy * 0.01)
            alpha = (30 + int(energy * 30)) if muted else (
                55 + int(energy * 70) + (30 if i % 3 == 0 else 0))
            # SPEAKING / LISTENING: accent on major spokes
            scol = accent.name() if (speaking or listening) and i % 3 == 0 else highlight.name()
            p.setPen(QPen(qcol(scol, min(230, alpha)), 0.85))
            p.drawLine(QLineF(cx + math.cos(a) * start_r,
                              cy + math.sin(a) * start_r,
                              cx + math.cos(a) * length,
                              cy + math.sin(a) * length))

        # secondary thinner spokes for density
        if not muted:
            for i in range(24):
                a = math.tau * i / 24 + phase * -0.15 + 0.4
                length = r * (0.12 + 0.05 * math.sin(i * 3.1 + phase)) * spoke_boost
                p.setPen(QPen(qcol(wire.name(), 40 + int(energy * 35)), 0.6))
                p.drawLine(QLineF(cx + math.cos(a) * r * 0.03,
                                  cy + math.sin(a) * r * 0.03,
                                  cx + math.cos(a) * length,
                                  cy + math.sin(a) * length))

        # ── bright core halo ───────────────────────────────────────────────
        core_halo_r = r * (0.22 if muted else (0.32 if speaking else 0.28))
        core_halo = QRadialGradient(cx, cy, core_halo_r)
        if muted:
            core_halo.setColorAt(0.0, qcol(C.MUTED_C, 90))
            core_halo.setColorAt(0.35, qcol(C.MUTED_C, 40))
            core_halo.setColorAt(1.0, qcol(C.MUTED_C, 0))
        else:
            core_halo.setColorAt(0.0, qcol(core_white.name(), 200 + int(energy * 55)))
            core_halo.setColorAt(0.18, qcol(highlight.name(), 160 + int(energy * 50)))
            core_halo.setColorAt(0.45, qcol(wire.name(), 70 + int(energy * 40)))
            core_halo.setColorAt(1.0, qcol(wire.name(), 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(core_halo))
        p.drawEllipse(QRectF(cx - core_halo_r, cy - core_halo_r,
                             core_halo_r * 2, core_halo_r * 2))
        p.setBrush(Qt.BrushStyle.NoBrush)

        # solid emitter — white-hot when speaking, soft when muted
        core_r = r * (0.020 if muted else (0.038 + energy * 0.016 if speaking
                                           else 0.032 + energy * 0.012))
        if muted:
            p.setPen(QPen(qcol(C.MUTED_C, 160), 1.0))
            p.setBrush(QBrush(qcol(C.MUTED_C, 120)))
        else:
            p.setPen(QPen(qcol(core_white.name(), 255), 1.2))
            p.setBrush(QBrush(qcol(core_white.name(), 230 + int(energy * 25))))
        p.drawEllipse(QPointF(cx, cy), core_r, core_r)

        # outer ring around the core — accent colour when listening/speaking
        p.setBrush(Qt.BrushStyle.NoBrush)
        ring_col = accent.name() if (speaking or listening) else (
            C.MUTED_C if muted else highlight.name())
        ring_a = 90 if muted else 180 + int(energy * 50)
        p.setPen(QPen(qcol(ring_col, ring_a), 1.4))
        p.drawEllipse(QPointF(cx, cy), core_r * 1.55, core_r * 1.55)

        # LISTENING: soft expanding “ping” ring (radar / mic pickup feel)
        if listening:
            ping = 0.5 + 0.5 * math.sin(phase * 1.1)
            ping_r = r * (0.55 + ping * 0.35)
            p.setPen(QPen(qcol(C.GREEN, int(35 + ping * 40)), 1.1))
            p.drawEllipse(QPointF(cx, cy), ping_r, ping_r)

        p.restore()

    # ── reactor core ─────────────────────────────────────────────────────────
    # The centrepiece for anyone who did not want a face looking back at them.
    # Built from the same budget as the head — software QPainter, no GPU — and
    # from the same principle: everything on it means something. The rings turn
    # at a rate the state sets, the spectrum ring is the real audio level, and
    # the core brightens with the voice. Nothing here is decoration that moves
    # for its own sake, which is what made the old glowing orb feel dead.

    def _core_colours(self):
        if self.muted:
            return qcol(C.MUTED_C), qcol(C.MUTED_C)
        if self.speaking:
            return qcol(C.PRI), qcol(C.ACC)
        if self.state in ("THINKING", "PROCESSING"):
            return qcol(C.PRI), qcol(C.ACC2)
        if self.state == "LISTENING":
            return qcol(C.PRI), qcol(C.GREEN)
        return qcol(C.PRI), qcol(C.PRI_DIM)

    def _paint_core(self, p: QPainter, cx: float, cy: float, r: float,
                    W: float = 0.0, H: float = 0.0):
        """Draw the reactor at (cx, cy) with outer radius r, using the whole
        canvas (W x H) for the marks that frame it."""
        main, acc = self._core_colours()
        bg = qcol(C.BG)
        amp = self._amp_disp
        t = self._core_phase
        live = (self.speaking or amp > 0.04) and not self.muted

        def blend(col: QColor, a: float) -> QColor:
            """Pre-mix onto the background instead of asking Qt to composite.
            The raster engine's opaque path is several times faster than its
            translucent one, and everything here is a line or an arc."""
            k = max(0.0, min(1.0, a))
            return QColor(int(bg.red()   + (col.red()   - bg.red())   * k),
                          int(bg.green() + (col.green() - bg.green()) * k),
                          int(bg.blue()  + (col.blue()  - bg.blue())  * k))

        p.setBrush(Qt.BrushStyle.NoBrush)

        # 1. The atmosphere. One radial gradient doing what a stack of discs did
        #    badly: a wide, soft body of light that gives the thing presence
        #    before any detail is read. This single element decides whether the
        #    HUD looks vast or looks small, so it is drawn first and drawn big.
        # Concentrated rather than spread: a gradient reaching the outer rim
        # washes the whole disc a flat dim blue and reads as fog. Ending it at
        # two thirds leaves it a body of light with somewhere to fall off to,
        # which is what makes it look lit rather than tinted.
        lift = 1.0 + 0.55 * amp + (0.18 if self.speaking else 0.0)
        p.setPen(Qt.PenStyle.NoPen)
        for gr, a0, a1 in ((r * 0.70, 0.30, 0.0), (r * 0.34, 0.34, 0.0)):
            g = QRadialGradient(cx, cy, gr)
            g.setColorAt(0.00, blend(main, min(0.95, a0 * lift)))
            g.setColorAt(0.45, blend(main, min(0.95, a0 * lift * 0.52)))
            g.setColorAt(0.78, blend(main, min(0.95, a0 * lift * 0.18)))
            g.setColorAt(1.00, blend(main, a1))
            p.setBrush(QBrush(g))
            p.drawEllipse(QRectF(cx - gr, cy - gr, gr * 2, gr * 2))
        p.setBrush(Qt.BrushStyle.NoBrush)

        # 2. Frame marks at the corners of the whole canvas, not of the circle.
        #    They are what set the scale: the eye reads the reactor as filling
        #    the room rather than sitting in the middle of it.
        if W > 40 and H > 40:
            m, arm = min(W, H) * 0.035, min(W, H) * 0.055
            p.setPen(QPen(blend(main, 0.45), 1.4))
            for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                x = cx + sx * (W / 2 - m)
                y = cy + sy * (H / 2 - m)
                p.drawLine(QLineF(x, y, x - sx * arm, y))
                p.drawLine(QLineF(x, y, x, y - sy * arm))

        # 3. Crosshair across the full canvas, broken around the core so it
        #    frames the reactor rather than crossing it.
        p.setPen(QPen(blend(main, 0.16), 1))
        gap = r * 0.62
        if W > 40:
            p.drawLine(QLineF(cx - W / 2, cy, cx - gap, cy))
            p.drawLine(QLineF(cx + gap, cy, cx + W / 2, cy))
        if H > 40:
            p.drawLine(QLineF(cx, cy - H / 2, cx, cy - gap))
            p.drawLine(QLineF(cx, cy + gap, cx, cy + H / 2))

        # 4. Two thin outer circles. Sparse on purpose — a dense ring reads as a
        #    grey band at this size, and restraint is what made the original
        #    look expensive.
        for rr, a in ((1.00, 0.34), (0.93, 0.16)):
            rad = r * rr
            p.setPen(QPen(blend(main, a), 1))
            p.drawEllipse(QRectF(cx - rad, cy - rad, rad * 2, rad * 2))

        # 5. Long, sparse graduations: 24 majors reaching well in from the rim,
        #    with shorter minors between them.
        major, minor = [], []
        for i in range(72):
            a = math.radians(i * 5.0)
            ca, sa = math.cos(a), math.sin(a)
            if i % 3 == 0:
                major.append(QLineF(cx + ca * r * 0.885, cy + sa * r * 0.885,
                                    cx + ca * r * 0.985, cy + sa * r * 0.985))
            else:
                minor.append(QLineF(cx + ca * r * 0.945, cy + sa * r * 0.945,
                                    cx + ca * r * 0.985, cy + sa * r * 0.985))
        p.setPen(QPen(blend(main, 0.42), 1.3))
        p.drawLines(major)
        p.setPen(QPen(blend(main, 0.18), 1))
        p.drawLines(minor)

        # 6. Sweeping arcs. Long spans, not dashes — the original's grandeur
        #    came from a few big strokes. Speed is the state: idle drifts,
        #    thinking hurries, speaking runs.
        rate = 1.0 + (1.9 if self.state in ("THINKING", "PROCESSING") else 0.0) \
                   + (1.2 if self.speaking else 0.0)
        for k, (rr, span, count, dirn, col, a, wid) in enumerate((
                (0.955, 118, 2, +1, acc,  0.75, 2.0),
                (0.845, 82,  3, -1, main, 0.38, 1.3),
                (0.760, 150, 1, +1, acc,  0.45, 1.6),
                (0.660, 64,  4, -1, main, 0.26, 1.1),
                (0.545, 128, 2, +1, main, 0.30, 1.2))):
            rad = r * rr
            p.setPen(QPen(blend(col, a), wid))
            box = QRectF(cx - rad, cy - rad, rad * 2, rad * 2)
            base = (t * rate * (9 + k * 6) * dirn) % 360.0
            for sgm in range(count):
                p.drawArc(box, int((base + sgm * (360.0 / count)) * 16),
                          int(span * 16))

        # 7. The voice, as a ring of graduations that grow with it. Kept out at
        #    a wide radius so it never crowds the middle.
        n = 60
        ring = r * 0.415
        spikes = []
        for i in range(n):
            a = math.radians(i * (360.0 / n))
            ca, sa = math.cos(a), math.sin(a)
            wob = 0.5 + 0.5 * math.sin(t * 2.3 + i * 0.42)
            idle = 0.018 + 0.012 * math.sin(t * 1.2 + i * 0.7)
            h = r * (idle + (amp * 0.20 * wob if live else 0.0))
            spikes.append(QLineF(cx + ca * ring, cy + sa * ring,
                                 cx + ca * (ring + h), cy + sa * (ring + h)))
        p.setPen(QPen(blend(acc if live else main, 0.25 + 0.5 * amp), 1.6))
        p.drawLines(spikes)

        # 8. The inner ring the name sits in.
        inner = r * 0.355
        p.setPen(QPen(blend(acc, 0.30 + 0.45 * amp), 1.5))
        p.drawEllipse(QRectF(cx - inner, cy - inner, inner * 2, inner * 2))

        # 9. The name, sized from the string rather than from the radius alone:
        #    "J.A.R.V.I.S" and a name someone renamed to "MAX" are very
        #    different widths, and a fixed fraction of r spills one of them past
        #    the ring it is supposed to sit inside.
        name = self._assistant_name or ""
        if name:
            space = max(1.0, r * 0.018)
            fsz = max(8, int(min(r * 0.105,
                                 (inner * 1.75) / max(1, len(name)) * 1.6 - space)))
            f = QFont("Courier New", fsz, QFont.Weight.Bold)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, space)
            p.setFont(f)
            p.setPen(QPen(blend(qcol(C.WHITE), 0.6 + 0.4 * min(1.0, amp * 2)), 1))
            p.drawText(QRectF(cx - r, cy - fsz, r * 2, fsz * 2),
                       Qt.AlignmentFlag.AlignCenter, name)


    def _paint_particle_sphere(self, p: QPainter, cx: float, cy: float, r: float) -> None:
        """High-quality point-cloud sphere (jarvis-main web UI).

        Fibonacci sphere, depth-sorted points, soft bloom, voice-reactive
        expansion. Tuned for a clean full-window minimal layout.
        """
        if r <= 2:
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        phase = self._core_phase
        amp = max(0.0, min(1.0, self._amp_disp))
        muted = self.muted
        speaking = self.speaking and not muted
        thinking = (not muted) and self.state in ("THINKING", "PROCESSING")
        listening = (not muted) and self.state == "LISTENING" and not speaking

        if muted:
            alvo, v_alvo, forca = 0.025, 0.0010, 0.12
        elif speaking:
            alvo = min(1.0, 0.20 + amp * 1.85)
            v_alvo, forca = 0.0065, 0.62
        elif thinking:
            alvo = 0.15 + 0.09 * math.sin(phase * 3.2)
            v_alvo, forca = 0.013, 0.48
        elif listening:
            alvo = min(1.0, 0.07 + amp * 1.15)
            v_alvo, forca = 0.0038, 0.58
        else:
            alvo = 0.035 + 0.028 * math.sin(phase * 1.15)
            v_alvo, forca = 0.0022, 0.32

        nivel = max(alvo, amp * 0.92) if (speaking or listening) else alvo
        self._particle_vel += (v_alvo - self._particle_vel) * 0.045
        self._particle_rot += self._particle_vel

        R = r * (1.0 + nivel * 0.28)

        # Soft bloom
        brilho = QRadialGradient(cx, cy, R * 2.2)
        a0 = int(20 + nivel * 60)
        a1 = int(5 + nivel * 14)
        brilho.setColorAt(0.0, QColor(255, 255, 255, a0))
        brilho.setColorAt(0.38, QColor(255, 255, 255, a1))
        brilho.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(brilho))
        p.drawEllipse(QRectF(cx - R * 2.2, cy - R * 2.2, R * 4.4, R * 4.4))

        cr = math.cos(self._particle_rot)
        sr = math.sin(self._particle_rot)
        inc = 0.40
        ci = math.cos(inc)
        si = math.sin(inc)
        t = phase

        # Two-pass draw (back then front) — same feel as the web UI, no per-frame sort cost
        pts = self._particle_pts
        for pass_front in (False, True):
            for px_, py_, pz_, pphase in pts:
                onda = 1.0 + nivel * forca * math.sin(pphase + t * 5.8 + py_ * 4.8)
                x = px_ * onda
                y = py_ * onda
                z = pz_ * onda
                x1 = x * cr + z * sr
                z1 = -x * sr + z * cr
                y1 = y * ci - z1 * si
                z2 = y * si + z1 * ci
                if pass_front and z2 < 0.04:
                    continue
                if not pass_front and z2 >= 0.04:
                    continue
                prof = (z2 + 1.3) / 2.6
                if prof < 0.02:
                    continue
                esc = 1.42 / (1.92 - z2 * 0.48)
                tam = max(0.7, (0.50 + 1.40 * max(0.0, min(1.0, prof))) * (1.0 + nivel * 0.32))
                alpha = max(0.05, min(1.0, 0.05 + 0.92 * prof * prof))

                if prof > 0.75:
                    col = QColor(255, 255, 255, int(alpha * 255))
                else:
                    base = QColor(C.PRI)
                    col = QColor(
                        int(base.red() * 0.30 + 255 * 0.70),
                        int(base.green() * 0.30 + 255 * 0.70),
                        int(base.blue() * 0.30 + 255 * 0.70),
                        int(alpha * 255),
                    )

                half = tam * 0.5
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(col))
                p.drawRect(QRectF(
                    cx + x1 * R * esc - half,
                    cy + y1 * R * esc - half,
                    tam, tam,
                ))

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():      # device not ready (e.g. 0-size during layout) — skip cleanly
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        _globe_mode = self.hud_style == "globe"
        p.fillRect(self.rect(), qcol(C.BG))

        W, H = self.width(), self.height()
        cx, cy = W / 2, H / 2
        fw = min(W, H)

        # grid dots — blitted from a cached layer; rebuilt only when the size
        # or the theme's ghost colour changes (so live re-theming still works).
        _gkey = (W, H, C.PRI_GHO)
        if self._grid_cache is None or self._grid_key != _gkey:
            self._grid_cache = self._make_grid(W, H)
            self._grid_key   = _gkey
        if not _globe_mode and self.hud_style != "particles":
            p.drawPixmap(0, 0, self._grid_cache)

        # ── main hologram ───────────────────────────────────────────────────
        # Sized to the band between the top of the canvas and the status line,
        # capped by width, so it fills the HUD at any window size — including
        # fullscreen — without ever colliding with the status text below.
        _sy_status = cy + fw * 0.40
        if self.hud_style == "particles":
            p.fillRect(self.rect(), QColor(C.BG))
            if getattr(self, "_minimal_fill", False):
                # Full-window sphere — slightly above geometric centre (jarvis-main)
                _cy = H * 0.42
                _r_part = min(W, H) * 0.22
            else:
                _band_t = 12.0
                _band_h = max(60.0, _sy_status - 12.0 - _band_t)
                _cy = _band_t + _band_h * 0.50
                _r_part = min(fw * 0.38, _band_h * 0.48)
            self._paint_particle_sphere(p, cx, _cy, _r_part)
        elif self.hud_style == "globe":
            _band_t = 12.0
            _band_h = max(60.0, _sy_status - 12.0 - _band_t)
            _r_globe = min(fw * 0.405, _band_h * 0.49)
            self._paint_hologram_globe(
                p, cx, _band_t + _band_h * 0.50, _r_globe)
        elif self._avatar is not None and self.hud_style == "face":
            _band_t = 12.0
            _band_h = max(60.0, _sy_status - 12.0 - _band_t)
            _r_head = min(fw * 0.355, _band_h / (self._avatar.SPAN + 0.08))
            _head_cy = _band_t + (_band_h - self._avatar.SPAN * _r_head) / 2.0 + _r_head

            _projection_h = self._avatar.SPAN * _r_head
            _projection_top = _head_cy - _projection_h / 2.0
            self._paint_projection_stage(p, cx, _projection_top,
                                         _r_head, _projection_h)

            if self.muted:
                _main = _acc = qcol(C.MUTED_C)
            else:
                _main = qcol(C.PRI)
                if self.speaking:
                    _acc = qcol(C.ACC)
                elif self.state in ("THINKING", "PROCESSING"):
                    _acc = qcol(C.ACC2)
                elif self.state == "LISTENING":
                    _acc = qcol(C.GREEN)
                else:
                    _acc = qcol(C.PRI)
            self._avatar.paint(p, cx, _head_cy, _r_head, _main, _acc, qcol(C.BG))

        # reactor core — the other centrepiece, and the fallback if the head
        # could not be built. There is no third path: the old face.png branch
        # was unreachable (no such file ships) and the bare orb it fell through
        # to is what this replaces.
        else:
            _band_t = 12.0
            _band_h = max(60.0, _sy_status - 12.0 - _band_t)
            _r = min(W * 0.46, _band_h / 2.0)
            self._paint_core(p, cx, _band_t + _band_h / 2.0, _r, W, _band_h)

        # status text + waveform — omitted in particles style (clean jarvis-main look;
        # the parent window shows a subtle status label instead)
        if self.hud_style == "particles":
            p.end()
            return

        # status text
        sy = _sy_status
        _globe_color = qcol(C.PRI) if self.hud_style == "globe" else None
        if self.muted:
            txt, col = "⊘  MIC MUDO", qcol(C.TEXT_BAD)
        elif self.speaking:
            txt, col = "●  FALANDO", _globe_color or qcol(C.ACC)
        elif self.state == "THINKING":
            sym = "◈" if self._blink else "◇"
            txt, col = f"{sym}  PENSANDO", qcol(C.TEXT_INFO)
        elif self.state == "PROCESSING":
            sym = "▷" if self._blink else "▶"
            txt, col = f"{sym}  PROCESSANDO", qcol(C.TEXT_INFO)
        elif self.state == "LISTENING":
            sym = "●" if self._blink else "○"
            txt, col = f"{sym}  OUVINDO", qcol(C.TEXT_GOOD)
        else:
            sym = "●" if self._blink else "○"
            state_text = {"SLEEPING": "EM ESPERA", "MUTED": "MIC MUDO"}.get(self.state, self.state)
            txt, col = f"{sym}  {state_text}", _globe_color or qcol(C.PRI)

        p.setPen(QPen(col, 1))
        p.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        p.drawText(QRectF(0, sy, W, 26), Qt.AlignmentFlag.AlignCenter, txt)

        # waveform — reacts to the real audio level (mic while listening,
        # JARVIS's own voice while speaking). Falls back to a gentle idle
        # ripple when there's no sound. _amp_disp is the smoothed 0–1 level.
        wy = sy + 30
        N, bw = 36, 8
        wx0 = (W - N * bw) / 2
        amp = self._amp_disp
        mid = (N - 1) / 2.0
        for i in range(N):
            if self.muted:
                hgt, cl = 2, qcol(C.MUTED_C)
            else:
                env     = (1.0 - abs(i - mid) / mid) ** 0.7      # center-weighted hump
                shimmer = 0.55 + 0.45 * math.sin(self._tick * 0.18 + i * 0.7)
                idle    = 3.0 + 2.0 * math.sin(self._tick * 0.09 + i * 0.6)
                hgt     = int(max(2, min(24, idle + amp * 22.0 * env * shimmer)))
                if amp > 0.05:
                    cl = (_globe_color or qcol(C.PRI)) if hgt > 12 else qcol(C.PRI_DIM)
                else:
                    cl = qcol(C.BORDER_B)
            p.fillRect(QRectF(wx0 + i * bw, wy + 20 - hgt, bw - 1, hgt), cl)

        p.end()   # end deterministically so the backing store never flushes an active painter

class MetricBar(QWidget):

    def __init__(self, label: str, color: str = C.PRI, parent=None):
        super().__init__(parent)
        self._label = label
        self._color = color
        self._value = 0.0       # 0–100
        self._text  = "--"
        self.setFixedHeight(38)
        self.setMinimumWidth(80)

    def set_value(self, pct: float, text: str):
        v = max(0.0, min(100.0, pct))
        if v == self._value and text == self._text:
            return          # unchanged — skip the repaint
        self._value = v
        self._text  = text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        W, H = self.width(), self.height()

        p.setBrush(QBrush(qcol(C.PANEL2)))
        p.setPen(QPen(qcol(C.BORDER_A), 1))
        p.drawRoundedRect(QRectF(1, 1, W - 2, H - 2), 4, 4)

        bar_h   = 4
        bar_y   = H - bar_h - 5
        bar_w   = W - 12
        bar_x   = 6
        fill_w  = int(bar_w * self._value / 100)

        p.setBrush(QBrush(qcol(C.BAR_BG)))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(QRectF(bar_x, bar_y, bar_w, bar_h), 2, 2)

        if self._value > 85:
            bar_col = qcol(C.RED)
        elif self._value > 65:
            bar_col = qcol(C.ACC)
        else:
            bar_col = qcol(self._color)

        if fill_w > 0:
            p.setBrush(QBrush(bar_col))
            p.drawRoundedRect(QRectF(bar_x, bar_y, fill_w, bar_h), 2, 2)

        p.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(8, 5, 50, 14), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._label)

        p.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        p.setPen(QPen(bar_col if self._text != "--" else qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(0, 4, W - 6, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, self._text)

        p.end()

class LogWidget(QTextEdit):
    _sig = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        # Cap scrollback so an hours-long session can't grow the document
        # without bound — keeps memory flat and every insert cheap. Oldest
        # lines drop off the top automatically.
        self.document().setMaximumBlockCount(600)
        self.setFont(QFont("Courier New", 9))
        self.setStyleSheet(f"""
            QTextEdit {{
                background: {C.PANEL};
                color: {C.TEXT};
                border: 1px solid {C.BORDER};
                border-radius: 4px;
                padding: 6px;
                selection-background-color: {C.PRI_GHO};
            }}
            QScrollBar:vertical {{
                background: {C.BG};
                width: 8px;
                border: none;
            }}
            QScrollBar::handle:vertical {{
                background: {C.BORDER_B};
                border-radius: 4px;
                min-height: 20px;
            }}
        """)
        self._queue = deque()
        self._typing  = False
        self._text    = ""
        self._pos     = 0
        self._tag     = "sys"
        self._ai_name_lc = "mark lvi"   # updated when assistant name changes
        self._tmr = QTimer(self)
        self._tmr.timeout.connect(self._step)
        self._sig.connect(self._enqueue)

    def append_log(self, text: str):
        self._sig.emit(text)

    def _enqueue(self, text: str):
        self._queue.append(text)
        if not self._typing:
            self._next()

    def _next(self):
        if not self._queue:
            self._typing = False
            return
        self._typing = True
        self._text   = self._queue.popleft()
        self._pos    = 0
        tl = self._text.lower()
        _ai_pfx = f"{self._ai_name_lc}:"
        if   tl.startswith("you:"):                              self._tag = "you"
        elif tl.startswith(_ai_pfx) or tl.startswith("jarvis:"): self._tag = "ai"
        elif tl.startswith("file:"):                             self._tag = "file"
        elif "err" in tl:                                        self._tag = "err"
        else:                                                    self._tag = "sys"
        self._tmr.start(16)

    def _step(self):
        if self._pos < len(self._text):
            chunk_size = 128 if len(self._queue) > 8 else 32
            end = min(len(self._text), self._pos + chunk_size)
            chunk = self._text[self._pos:end]
            cur = self.textCursor()
            fmt = cur.charFormat()
            col = {
                "you":  qcol(C.WHITE),
                "ai":   qcol(C.PRI),
                "err":  qcol(C.TEXT_BAD),
                "file": qcol(C.GREEN),
                # SYS lines are the bulk of the log. Amber fought the cyan HUD
                # and, being a fixed status colour rather than a hue-linked one,
                # stayed amber even after the accent picker retinted everything
                # else. TEXT_MED follows the theme and drops the contrast to a
                # level you can read past.
                "sys":  qcol(C.TEXT_MED),
            }.get(self._tag, qcol(C.TEXT))
            fmt.setForeground(QBrush(col))
            cur.movePosition(cur.MoveOperation.End)
            cur.insertText(chunk, fmt)
            self.setTextCursor(cur)
            self.ensureCursorVisible()
            self._pos = end
        else:
            self._tmr.stop()
            cur = self.textCursor()
            cur.movePosition(cur.MoveOperation.End)
            cur.insertText("\n")
            self.setTextCursor(cur)
            self.ensureCursorVisible()
            QTimer.singleShot(20, self._next)

_FILE_ICONS = {
    # Text labels render in the interface accent, unlike platform-colored emoji.
    "image": "IMG", "video": "VID", "audio": "AUD", "pdf": "PDF",
    "word": "DOC", "excel": "XLS", "code": "</>", "archive": "ZIP",
    "pptx": "PPT", "text": "TXT", "data": "DAT", "unknown": "FILE",
}
_EXT_TO_CAT = {
    **dict.fromkeys(["jpg","jpeg","png","gif","webp","bmp","tiff","svg","ico"], "image"),
    **dict.fromkeys(["mp4","avi","mov","mkv","wmv","flv","webm","m4v"],         "video"),
    **dict.fromkeys(["mp3","wav","ogg","m4a","aac","flac","wma","opus"],        "audio"),
    **dict.fromkeys(["pdf"],                                                     "pdf"),
    **dict.fromkeys(["doc","docx"],                                              "word"),
    **dict.fromkeys(["xls","xlsx","ods"],                                        "excel"),
    **dict.fromkeys(["ppt","pptx"],                                              "pptx"),
    **dict.fromkeys(["py","js","ts","jsx","tsx","html","css","java","c","cpp",
                     "cs","go","rs","rb","php","swift","kt","sh","sql","lua"],   "code"),
    **dict.fromkeys(["zip","rar","tar","gz","7z","bz2","xz"],                   "archive"),
    **dict.fromkeys(["txt","md","rst","log"],                                    "text"),
    **dict.fromkeys(["csv","tsv","json","xml"],                                  "data"),
}

def _file_category(path: Path) -> str:
    return _EXT_TO_CAT.get(path.suffix.lower().lstrip("."), "unknown")

def _fmt_size(size: int) -> str:
    if   size < 1024:    return f"{size} B"
    elif size < 1024**2: return f"{size/1024:.1f} KB"
    elif size < 1024**3: return f"{size/1024**2:.1f} MB"
    else:                return f"{size/1024**3:.1f} GB"


class FileDropZone(QWidget):
    file_selected = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(100)
        self._current_file: str | None = None
        self._hovering  = False
        self._drag_over = False
        self._dash_offset = 0.0
        self._anim_tmr = QTimer(self)
        self._anim_tmr.timeout.connect(self._animate)
        self._anim_tmr.start(40)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._canvas = _DropCanvas(self)
        layout.addWidget(self._canvas)

    def _animate(self):
        # The marching-ants dashed border is only meaningful while the user is
        # hovering or dragging a file over the zone. When idle, skip the repaint
        # entirely instead of redrawing the whole zone 25×/s forever — that idle
        # repaint held the GIL and stole time from the audio/response threads.
        if not (self._hovering or self._drag_over):
            return
        self._dash_offset = (self._dash_offset + 0.8) % 20
        self._canvas.update()

    def dragEnterEvent(self, e: QDragEnterEvent):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._drag_over = True; self._canvas.update()

    def dragLeaveEvent(self, e):
        self._drag_over = False; self._canvas.update()

    def dropEvent(self, e: QDropEvent):
        self._drag_over = False
        urls = e.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if Path(path).is_file():
                self._set_file(path)
        self._canvas.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._browse()

    def enterEvent(self, e):
        self._hovering = True; self._canvas.update()

    def leaveEvent(self, e):
        self._hovering = False; self._canvas.update()

    def current_file(self) -> str | None:
        return self._current_file

    def clear_file(self):
        self._current_file = None; self._canvas.update()

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Selecione um arquivo para o JARVIS", str(Path.home()),
            "All Files (*.*);;"
            "Images (*.jpg *.jpeg *.png *.gif *.webp *.bmp *.svg);;"
            "Documents (*.pdf *.docx *.txt *.md *.pptx);;"
            "Data (*.csv *.xlsx *.json *.xml);;"
            "Code (*.py *.js *.ts *.html *.css *.java *.cpp *.go);;"
            "Audio (*.mp3 *.wav *.ogg *.m4a *.aac *.flac);;"
            "Video (*.mp4 *.avi *.mov *.mkv *.wmv *.webm);;"
            "Archives (*.zip *.rar *.tar *.gz *.7z)",
        )
        if path:
            self._set_file(path)

    def _set_file(self, path: str):
        self._current_file = path
        self._canvas.update()
        self.file_selected.emit(path)


class _DropCanvas(QWidget):
    def __init__(self, zone: FileDropZone):
        super().__init__(zone)
        self._z = zone

    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        z    = self._z
        W, H = self.width(), self.height()
        pad  = 6
        rect = QRectF(pad, pad, W - pad * 2, H - pad * 2)

        bg_col = qcol(C.PRI_GHO if z._drag_over else (C.PANEL2 if z._hovering else C.PANEL))
        p.setBrush(QBrush(bg_col)); p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(rect, 6, 6)

        if z._current_file:   border_col = qcol(C.GREEN, 200)
        elif z._drag_over:    border_col = qcol(C.PRI, 230)
        elif z._hovering:     border_col = qcol(C.BORDER_B, 200)
        else:                 border_col = qcol(C.BORDER, 160)

        pen = QPen(border_col, 1.5, Qt.PenStyle.DashLine)
        pen.setDashOffset(z._dash_offset)
        p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(rect, 6, 6)

        if z._current_file:   self._paint_file(p, W, H)
        elif z._drag_over:    self._paint_drag_over(p, W, H)
        else:                 self._paint_idle(p, W, H, z._hovering)

        p.end()

    def _paint_idle(self, p, W, H, hover):
        cx, cy = W / 2, H / 2
        col = qcol(C.PRI_DIM if not hover else C.PRI)
        p.setPen(QPen(col, 2)); p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawLine(QPointF(cx, cy - 14), QPointF(cx, cy + 4))
        p.drawLine(QPointF(cx - 8, cy - 6), QPointF(cx, cy - 14))
        p.drawLine(QPointF(cx + 8, cy - 6), QPointF(cx, cy - 14))
        p.drawLine(QPointF(cx - 14, cy + 4), QPointF(cx + 14, cy + 4))
        p.setFont(QFont("Courier New", 8))
        p.setPen(QPen(qcol(C.PRI_DIM if not hover else C.TEXT), 1))
        p.drawText(QRectF(0, cy + 8, W, 16), Qt.AlignmentFlag.AlignCenter,
                   "Drop file here  or  Click to Browse")
        p.setFont(QFont("Courier New", 7))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(0, cy + 24, W, 14), Qt.AlignmentFlag.AlignCenter,
                   "Imagens · Vídeo · Áudio · PDF · Documentos · Código · Dados")

    def _paint_drag_over(self, p, W, H):
        cx, cy = W / 2, H / 2
        p.setFont(QFont("Courier New", 20))
        p.setPen(QPen(qcol(C.PRI), 1))
        p.drawText(QRectF(0, cy - 24, W, 32), Qt.AlignmentFlag.AlignCenter, "⬇")
        p.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        p.setPen(QPen(qcol(C.PRI), 1))
        p.drawText(QRectF(0, cy + 12, W, 16), Qt.AlignmentFlag.AlignCenter, "Release to load")

    def _paint_file(self, p, W, H):
        path = Path(self._z._current_file)
        cat  = _file_category(path)
        icon = _FILE_ICONS.get(cat, _FILE_ICONS["unknown"])
        size_str = _fmt_size(path.stat().st_size)
        ext_str  = path.suffix.upper().lstrip(".") or "FILE"

        block_x, block_w = 10, 60
        p.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        p.setPen(QPen(qcol(C.PRI), 1))
        p.drawText(QRectF(block_x, 0, block_w, H), Qt.AlignmentFlag.AlignCenter, icon)

        tx = block_x + block_w + 6
        tw = W - tx - 38

        p.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        p.setPen(QPen(qcol(C.WHITE), 1))
        name = path.name if len(path.name) <= 34 else path.name[:31] + "..."
        p.drawText(QRectF(tx, H * 0.18, tw, 16),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)

        p.setFont(QFont("Courier New", 7))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        p.drawText(QRectF(tx, H * 0.18 + 18, tw, 14),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{ext_str}  ·  {size_str}")

        p.setFont(QFont("Courier New", 6))
        p.setPen(QPen(qcol(C.TEXT_DIM), 1))
        par = str(path.parent)
        if len(par) > 42: par = "…" + par[-41:]
        p.drawText(QRectF(tx, H * 0.18 + 34, tw, 12),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, par)

        p.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        p.setPen(QPen(qcol(C.RED, 180), 1))
        p.drawText(QRectF(W - 34, 0, 28, H), Qt.AlignmentFlag.AlignCenter, "✕")

    def mousePressEvent(self, e):
        z = self._z
        if z._current_file and e.pos().x() > self.width() - 34:
            z.clear_file()
        else:
            z.mousePressEvent(e)


class _CameraPreview(QWidget):
    """Floating overlay that briefly shows what the camera captured."""

    _W, _H = 244, 188

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            _CameraPreview {{
                background: {C.DARK};
                border: 1px solid {C.PRI};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._W)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 5, 6, 6)
        lay.setSpacing(4)

        hdr = QHBoxLayout()
        title = QLabel("◈  ENTRADA VISUAL")
        title.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(title)
        hdr.addStretch()
        close_btn = QPushButton("✕")
        close_btn.setFixedSize(16, 16)
        close_btn.setFont(QFont("Courier New", 8))
        close_btn.setStyleSheet(
            f"color: {C.TEXT_DIM}; background: transparent; border: none;"
        )
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.hide)
        hdr.addWidget(close_btn)
        lay.addLayout(hdr)

        self._img_lbl = QLabel()
        self._img_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._img_lbl.setStyleSheet("background: transparent;")
        lay.addWidget(self._img_lbl)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

        self.hide()

    def show_frame(self, img_bytes: bytes) -> None:
        px = QPixmap()
        px.loadFromData(img_bytes)
        if not px.isNull():
            max_w = self._W - 12
            scaled = px.scaled(
                max_w, 160,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._img_lbl.setPixmap(scaled)
            self._img_lbl.setFixedSize(scaled.width(), scaled.height())
            self.adjustSize()
        self.show()
        self.raise_()
        self._timer.start(6_000)   # auto-dismiss after 6 s


class SetupOverlay(QWidget):
    done = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            SetupOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)

        detected = {"darwin": "mac", "windows": "windows"}.get(
            _OS.lower(), "linux"
        )
        self._sel_os = detected

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 22, 30, 22)
        layout.setSpacing(8)

        def _lbl(txt, font_size=9, bold=False, color=C.PRI,
                 align=Qt.AlignmentFlag.AlignCenter):
            w = QLabel(txt)
            w.setAlignment(align)
            w.setFont(QFont("Courier New", font_size,
                            QFont.Weight.Bold if bold else QFont.Weight.Normal))
            w.setStyleSheet(f"color: {color}; background: transparent;")
            return w

        layout.addWidget(_lbl("◈  CONFIGURAÇÃO NECESSÁRIA", 13, True))
        layout.addWidget(_lbl("Configure o J.A.R.V.I.S. antes de iniciar.", 9, color=C.PRI_DIM))
        layout.addSpacing(6)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER};"); layout.addWidget(sep)
        layout.addSpacing(4)

        layout.addWidget(_lbl("CHAVE DA API GEMINI", 8, color=C.TEXT_DIM,
                               align=Qt.AlignmentFlag.AlignLeft))
        self._key_input = QLineEdit()
        self._key_input.setEchoMode(QLineEdit.EchoMode.Password)
        self._key_input.setPlaceholderText("AIza…")
        self._key_input.setFont(QFont("Courier New", 10))
        self._key_input.setFixedHeight(32)
        self._key_input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.DARK}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 3px; padding: 4px 8px;
            }}
            QLineEdit:focus {{ border: 1px solid {C.PRI}; }}
        """)
        layout.addWidget(self._key_input)
        layout.addSpacing(12)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"color: {C.BORDER};"); layout.addWidget(sep2)
        layout.addSpacing(4)

        layout.addWidget(_lbl("SISTEMA OPERACIONAL", 8, color=C.TEXT_DIM,
                               align=Qt.AlignmentFlag.AlignLeft))
        det_name = {"windows": "Windows", "mac": "macOS", "linux": "Linux"}[detected]
        layout.addWidget(_lbl(f"Auto-detected: {det_name}", 8, color=C.ACC2,
                               align=Qt.AlignmentFlag.AlignLeft))

        os_row = QHBoxLayout(); os_row.setSpacing(6)
        self._os_btns: dict[str, QPushButton] = {}
        for key, label in [("windows","⊞  Windows"),("mac","  macOS"),("linux","◈  Linux")]:
            btn = QPushButton(label)
            btn.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
            btn.setFixedHeight(32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, k=key: self._sel(k))
            os_row.addWidget(btn)
            self._os_btns[key] = btn
        layout.addLayout(os_row)
        self._sel(detected)
        layout.addSpacing(12)

        init_btn = QPushButton("▸  INICIAR SISTEMA")
        init_btn.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
        init_btn.setFixedHeight(36)
        init_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        init_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 3px;
            }}
            QPushButton:hover {{
                background: {C.PRI_GHO}; border: 1px solid {C.PRI};
            }}
        """)
        init_btn.clicked.connect(self._submit)
        layout.addWidget(init_btn)

    def _sel(self, key: str):
        self._sel_os = key
        pal = {"windows": (C.PRI, C.PRI_GHO), "mac": (C.ACC2, C.PRI_GHO),
               "linux": (C.GREEN, C.PRI_GHO)}
        for k, btn in self._os_btns.items():
            if k == key:
                fg, bg = pal[k]
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {fg}; color: {bg};
                        border: none; border-radius: 3px; font-weight: bold;
                    }}
                """)
            else:
                btn.setStyleSheet(f"""
                    QPushButton {{
                        background: {C.DARK}; color: {C.TEXT_DIM};
                        border: 1px solid {C.BORDER}; border-radius: 3px;
                    }}
                    QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
                """)

    def _submit(self):
        key = self._key_input.text().strip()
        if not key:
            self._key_input.setStyleSheet(
                self._key_input.styleSheet() +
                f" QLineEdit {{ border: 1px solid {C.RED}; }}"
            )
            return
        self.done.emit(key, self._sel_os)


class HueWheel(QWidget):
    """
    Circular colour picker. The user drags the handle (small white circle)
    around the wheel to choose from ALL hues. The filled circle in the centre
    is a live preview of the selected colour.
    """

    hue_picked    = pyqtSignal(str)   # while dragging (live)
    hue_committed = pyqtSignal(str)   # when the handle is released

    _RING = 16   # ring thickness (px)

    def __init__(self, initial_hex: str = DEFAULT_UI_COLOR, parent=None):
        super().__init__(parent)
        self.setFixedSize(148, 148)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._hue  = 0.53
        self._drag = False
        self.set_color(initial_hex)

    # ── API ──────────────────────────────────────────────────────────────────
    def color(self) -> str:
        return QColor.fromHsvF(self._hue, 1.0, 1.0).name()

    def set_color(self, hex_str: str):
        c = QColor((hex_str or "").strip())
        if c.isValid() and c.hsvHueF() >= 0:
            self._hue = c.hsvHueF()
            self.update()

    # ── geometry helpers ─────────────────────────────────────────────────────
    def _ring_rect(self) -> QRectF:
        m = self._RING / 2 + 3
        return QRectF(self.rect()).adjusted(m, m, -m, -m)

    def _hue_from_pos(self, pos: QPointF) -> float:
        c  = QRectF(self.rect()).center()
        dx = pos.x() - c.x()
        dy = c.y() - pos.y()          # screen y goes down — flip to math axis
        ang = math.atan2(dy, dx)      # [-π, π], counter-clockwise
        return (ang / (2 * math.pi)) % 1.0

    # ── drawing ──────────────────────────────────────────────────────────────
    def paintEvent(self, _):
        p = QPainter(self)
        if not p.isActive():
            return
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect   = self._ring_rect()
        center = rect.center()

        grad = QConicalGradient(center, 0)
        for i in range(0, 361, 20):
            grad.setColorAt(i / 360.0, QColor.fromHsvF((i % 360) / 360.0, 1.0, 1.0))
        p.setPen(QPen(QBrush(grad), self._RING))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)

        # centre preview circle
        preview = QColor.fromHsvF(self._hue, 1.0, 1.0)
        inner   = rect.adjusted(30, 30, -30, -30)
        p.setPen(QPen(qcol(C.BORDER_B), 1))
        p.setBrush(QBrush(preview))
        p.drawEllipse(inner)

        # draggable handle
        r   = rect.width() / 2
        ang = self._hue * 2 * math.pi
        hx  = center.x() + r * math.cos(ang)
        hy  = center.y() - r * math.sin(ang)
        p.setPen(QPen(QColor(C.DARK), 2))
        p.setBrush(QBrush(QColor(C.WHITE)))
        p.drawEllipse(QPointF(hx, hy), 7.5, 7.5)
        p.end()

    # ── fare ─────────────────────────────────────────────────────────────────
    def mousePressEvent(self, e):
        self._drag = True
        self._hue  = self._hue_from_pos(e.position())
        self.update()
        self.hue_picked.emit(self.color())

    def mouseMoveEvent(self, e):
        if self._drag:
            self._hue = self._hue_from_pos(e.position())
            self.update()
            self.hue_picked.emit(self.color())

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = False
            self.hue_committed.emit(self.color())


class PaletteColorTower(QWidget):
    """Vertical hue tower for quickly changing one palette role."""

    color_changed = pyqtSignal(str)
    color_committed = pyqtSignal(str)

    def __init__(self, color: str, parent=None):
        super().__init__(parent)
        self._color = QColor(color) if QColor(color).isValid() else QColor(C.WHITE)
        self._dragging = False
        self.setObjectName("PaletteColorTower")
        self.setFixedSize(22, 102)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Arraste na torre vertical para alterar a matiz")

    def set_color(self, color: str):
        candidate = QColor(color)
        if candidate.isValid():
            self._color = candidate
            self.update()

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        for index in range(13):
            hue = (index / 12.0) % 1.0
            gradient.setColorAt(index / 12.0, QColor.fromHsvF(hue, 1.0, 1.0))
        painter.setPen(QPen(QColor(C.WHITE), 1))
        painter.setBrush(QBrush(gradient))
        painter.drawRoundedRect(rect, 4, 4)
        hue = self._color.hsvHueF()
        if hue < 0:
            hue = 0.0
        y = rect.top() + hue * rect.height()
        painter.setPen(QPen(QColor(C.BG), 3))
        painter.drawLine(QPointF(rect.left() - 1, y), QPointF(rect.right() + 1, y))
        painter.setPen(QPen(QColor(C.WHITE), 1))
        painter.drawLine(QPointF(rect.left() - 1, y), QPointF(rect.right() + 1, y))

    def _pick(self, y: float):
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        ratio = max(0.0, min(1.0, (y - rect.top()) / max(1.0, rect.height())))
        hue = ratio % 1.0
        sat = self._color.hsvSaturationF()
        value = self._color.valueF()
        if sat < 0.15:
            sat = 0.9
        if value < 0.25:
            value = 0.95
        self._color = QColor.fromHsvF(hue, sat, value)
        self.update()
        self.color_changed.emit(self._color.name())

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._pick(event.position().y())

    def mouseMoveEvent(self, event):
        if self._dragging and event.buttons() & Qt.MouseButton.LeftButton:
            self._pick(event.position().y())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.color_committed.emit(self._color.name())


_PALETTE_LABELS = {
    "BG": "Fundo geral", "PANEL": "Painéis", "PANEL2": "Painéis elevados",
    "BORDER": "Bordas", "BORDER_B": "Bordas fortes", "BORDER_A": "Bordas suaves",
    "PRI": "Destaque principal", "PRI_DIM": "Destaque secundário",
    "PRI_GHO": "Fundo do destaque", "ACC": "Acento", "ACC2": "Acento claro",
    "GREEN": "Estado positivo", "GREEN_D": "Estado positivo escuro",
    "RED": "Estado de alerta", "MUTED_C": "Estado inativo",
    "TEXT": "Texto principal", "TEXT_DIM": "Texto discreto",
    "TEXT_MED": "Texto intermediário", "WHITE": "Branco de interface",
    "DARK": "Fundo escuro", "BAR_BG": "Barras e trilhos",
    "TEXT_GOOD": "Texto de sucesso", "TEXT_INFO": "Texto informativo",
    "TEXT_BAD": "Texto de erro",
}


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _hls_hex(hue: float, lightness: float, saturation: float) -> str:
    r, g, b = colorsys.hls_to_rgb(float(hue) % 1.0, _clamp01(lightness), _clamp01(saturation))
    return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))


def _rgb_hex(r: int, g: int, b: int) -> str:
    return "#%02x%02x%02x" % (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))


def generate_harmonized_palette(base_hex: str) -> dict[str, str]:
    """Create a contrast-safe palette from one chosen base colour.

    Dark bases produce tinted near-black surfaces and bright text. Light bases
    produce pale surfaces and dark text. Accent roles use related hues while
    success/error roles retain recognizable meanings.
    """
    if not _valid_hex_color(base_hex):
        return dict(DEFAULT_UI_PALETTE)
    raw = base_hex.strip().lower()
    r = int(raw[1:3], 16) / 255.0
    g = int(raw[3:5], 16) / 255.0
    b = int(raw[5:7], 16) / 255.0
    hue, lightness, saturation = colorsys.rgb_to_hls(r, g, b)
    chromatic = saturation >= 0.10

    # Neutral near-black intentionally maps to the classic monochrome theme.
    if not chromatic and lightness <= 0.025:
        return dict(DEFAULT_UI_PALETTE)

    if lightness < 0.78:
        if not chromatic:
            # Neutral grey base: preserve a monochrome ladder with clear steps.
            bg_level = max(0.008, min(0.075, lightness * 0.18))
            panel_level = min(0.12, bg_level + 0.035)
            panel2_level = min(0.17, bg_level + 0.075)
            border_level = min(0.28, bg_level + 0.17)
            border_b_level = min(0.58, bg_level + 0.43)
            bg = _hls_hex(0.0, bg_level, 0.0)
            panel = _hls_hex(0.0, panel_level, 0.0)
            panel2 = _hls_hex(0.0, panel2_level, 0.0)
            border = _hls_hex(0.0, border_level, 0.0)
            border_b = _hls_hex(0.0, border_b_level, 0.0)
            border_a = _hls_hex(0.0, min(0.38, bg_level + 0.25), 0.0)
            primary = "#f5f5f5"
            primary_dim = "#bcbcbc"
            ghost = "#222222"
            accent = "#ededed"
            accent2 = "#d9d9d9"
        else:
            # Keep the selected hue in the surfaces, but lower saturation and
            # luminance so it behaves as a background rather than a neon block.
            surface_sat = min(0.38, saturation * 0.48)
            bg = _hls_hex(hue, 0.025, surface_sat)
            panel = _hls_hex(hue, 0.055, surface_sat)
            panel2 = _hls_hex(hue, 0.095, min(0.42, saturation * 0.55))
            border = _hls_hex(hue, 0.205, min(0.42, saturation * 0.55))
            border_b = _hls_hex(hue, 0.46, min(0.36, saturation * 0.42))
            border_a = _hls_hex(hue, 0.29, min(0.32, saturation * 0.38))
            main_sat = max(0.48, min(0.86, saturation))
            primary = _hls_hex(hue, 0.70, main_sat)
            primary_dim = _hls_hex(hue, 0.52, max(0.28, saturation * 0.75))
            ghost = _hls_hex(hue, 0.14, min(0.55, saturation * 0.72))
            accent = _hls_hex(hue + 0.075, 0.72, max(0.32, saturation * 0.70))
            accent2 = _hls_hex(hue + 0.075, 0.84, max(0.18, saturation * 0.42))

        palette = {
            "BG": bg, "PANEL": panel, "PANEL2": panel2,
            "BORDER": border, "BORDER_B": border_b, "BORDER_A": border_a,
            "PRI": primary, "PRI_DIM": primary_dim, "PRI_GHO": ghost,
            "ACC": accent, "ACC2": accent2,
            "GREEN": "#8bd2a8", "GREEN_D": "#416e54", "RED": "#df9297",
            "MUTED_C": "#858b96", "TEXT": "#f2f4f7", "TEXT_DIM": "#9299a4",
            "TEXT_MED": "#c5cbd4", "WHITE": "#ffffff", "DARK": "#05070b",
            "BAR_BG": panel2, "TEXT_GOOD": "#a4dfb9", "TEXT_INFO": "#a8cce5",
            "TEXT_BAD": "#e5a1a5",
        }
    else:
        # A bright selected colour creates a light theme with dark readable text.
        # The base hue softly tints surfaces rather than flooding the whole UI.
        tint_sat = min(0.12, saturation * 0.10) if chromatic else 0.0
        bg = _hls_hex(hue, 0.975, tint_sat)
        panel = _hls_hex(hue, 0.945, tint_sat)
        panel2 = _hls_hex(hue, 0.905, min(0.16, saturation * 0.14) if chromatic else 0.0)
        border = _hls_hex(hue, 0.82, min(0.18, saturation * 0.20) if chromatic else 0.0)
        border_b = _hls_hex(hue, 0.56, min(0.22, saturation * 0.25) if chromatic else 0.0)
        border_a = _hls_hex(hue, 0.75, min(0.14, saturation * 0.18) if chromatic else 0.0)
        if chromatic:
            primary = _hls_hex(hue, 0.29, max(0.48, saturation))
            primary_dim = _hls_hex(hue, 0.40, max(0.32, saturation * 0.82))
            ghost = _hls_hex(hue, 0.89, min(0.18, saturation * 0.24))
            accent = _hls_hex(hue + 0.075, 0.34, max(0.38, saturation * 0.80))
            accent2 = _hls_hex(hue + 0.075, 0.46, max(0.24, saturation * 0.52))
        else:
            primary, primary_dim, ghost = "#252525", "#555555", "#e4e4e4"
            accent, accent2 = "#343434", "#666666"
        palette = {
            "BG": bg, "PANEL": panel, "PANEL2": panel2,
            "BORDER": border, "BORDER_B": border_b, "BORDER_A": border_a,
            "PRI": primary, "PRI_DIM": primary_dim, "PRI_GHO": ghost,
            "ACC": accent, "ACC2": accent2,
            "GREEN": "#26784c", "GREEN_D": "#b9dfca", "RED": "#b33d4c",
            "MUTED_C": "#77808b", "TEXT": "#202833", "TEXT_DIM": "#707986",
            "TEXT_MED": "#4c5662", "WHITE": "#ffffff", "DARK": "#f8f9fb",
            "BAR_BG": panel2, "TEXT_GOOD": "#246b47", "TEXT_INFO": "#315f83",
            "TEXT_BAD": "#a43443",
        }

    # Guarantee the exact set expected by C and the existing stylesheet code.
    result = dict(DEFAULT_UI_PALETTE)
    result.update(palette)
    return result


class PaletteColorCard(QFrame):
    """One palette role with a vertical hue tower, hex field and full picker."""

    color_changed = pyqtSignal(str, str)

    def __init__(self, key: str, value: str, parent=None):
        super().__init__(parent)
        self.key = key
        self._value = value
        self.setObjectName("paletteColorCard")
        self.setMinimumWidth(150)
        self.setStyleSheet(
            f"QFrame#paletteColorCard {{ background: {C.PANEL}; "
            f"border: 1px solid {C.BORDER}; border-radius: 7px; }}"
        )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 7, 8, 8)
        layout.setSpacing(5)
        title = QLabel(_PALETTE_LABELS.get(key, key))
        title.setWordWrap(True)
        title.setMinimumHeight(28)
        title.setStyleSheet(f"color: {C.TEXT}; background: transparent; font-weight: bold;")
        layout.addWidget(title)
        row = QHBoxLayout()
        row.setSpacing(7)
        self.tower = PaletteColorTower(value)
        self.tower.color_changed.connect(self._tower_preview)
        self.tower.color_committed.connect(self._set_color)
        row.addWidget(self.tower, 0, Qt.AlignmentFlag.AlignVCenter)
        side = QVBoxLayout()
        side.setSpacing(5)
        self.hex_input = QLineEdit(value)
        self.hex_input.setMaxLength(7)
        self.hex_input.setFixedHeight(27)
        self.hex_input.setPlaceholderText("#RRGGBB")
        self.hex_input.setStyleSheet(
            f"QLineEdit {{ background: {C.DARK}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 3px; }}"
        )
        self.hex_input.editingFinished.connect(self._commit_hex)
        side.addWidget(self.hex_input)
        self.choose_btn = QPushButton("ESCOLHER")
        self.choose_btn.setFixedHeight(27)
        self.choose_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.choose_btn.clicked.connect(self._choose_color)
        side.addWidget(self.choose_btn)
        self.swatch = QFrame()
        self.swatch.setFixedHeight(16)
        side.addWidget(self.swatch)
        side.addStretch(1)
        row.addLayout(side, 1)
        layout.addLayout(row)
        self._refresh()

    def _refresh(self):
        self.hex_input.blockSignals(True)
        self.hex_input.setText(self._value)
        self.hex_input.blockSignals(False)
        self.tower.set_color(self._value)
        self.swatch.setStyleSheet(
            f"QFrame {{ background: {self._value}; border: 1px solid {C.BORDER_B}; border-radius: 3px; }}"
        )
        self.choose_btn.setStyleSheet(
            f"QPushButton {{ background: {C.PANEL2}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; font-size: 8px; }}"
            f"QPushButton:hover {{ border-color: {C.PRI}; }}"
        )

    def _tower_preview(self, color: str):
        candidate = QColor(color)
        if not candidate.isValid():
            return
        self._value = candidate.name().lower()
        self._refresh()

    def _set_color(self, color: str):
        candidate = QColor(color)
        if not candidate.isValid():
            return
        self._value = candidate.name().lower()
        self._refresh()
        self.color_changed.emit(self.key, self._value)

    def _commit_hex(self):
        candidate = QColor(self.hex_input.text().strip())
        if candidate.isValid():
            self._set_color(candidate.name())
        else:
            self._refresh()

    def _choose_color(self):
        selected = QColorDialog.getColor(QColor(self._value), self,
                                         f"Cor — {_PALETTE_LABELS.get(self.key, self.key)}")
        if selected.isValid():
            self._set_color(selected.name())

    def set_color(self, color: str):
        candidate = QColor(color)
        if candidate.isValid():
            self._value = candidate.name().lower()
            self._refresh()

    def color(self) -> str:
        return self._value


class PaletteEditorOverlay(QWidget):
    """Master colour generator plus manual per-role palette editor."""

    saved = pyqtSignal(object, str)
    _OW, _OH = 940, 720

    def __init__(self, palette: dict[str, str] | None = None, parent=None,
                 base_color: str | None = None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("PaletteEditorOverlay")
        self._initial = dict(DEFAULT_UI_PALETTE)
        if isinstance(palette, dict):
            for key in _PALETTE_KEYS:
                value = palette.get(key)
                if _valid_hex_color(value):
                    self._initial[key] = str(value).lower()
        self._working = dict(self._initial)
        self._initial_base_color = (base_color or get_ui_base_color() or "#000000").lower()
        if not _valid_hex_color(self._initial_base_color):
            self._initial_base_color = "#000000"
        self._base_color = self._initial_base_color
        self.on_preview = None
        self.setStyleSheet(
            f"QWidget#PaletteEditorOverlay {{ background: {C.DARK}; "
            f"border: 1px solid {C.BORDER_B}; border-radius: 8px; }}"
        )
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(8)
        title = QLabel("PALETA HARMÔNICA — TODA A INTERFACE")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"color: {C.PRI}; background: transparent; font-size: 13px; font-weight: bold;")
        outer.addWidget(title)
        subtitle = QLabel(
            "Escolha uma cor-base. O J.A.R.V.I.S. combina fundo, painéis, textos, bordas e destaques "
            "com contraste; depois você pode ajustar cada função individualmente."
        )
        subtitle.setWordWrap(True)
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent; font-size: 9px;")
        outer.addWidget(subtitle)

        # Master/base colour controls.
        master_box = QFrame()
        master_box.setObjectName("paletteMasterBox")
        master_box.setStyleSheet(
            f"QFrame#paletteMasterBox {{ background: {C.PANEL}; "
            f"border: 1px solid {C.BORDER}; border-radius: 7px; }}"
        )
        master_layout = QHBoxLayout(master_box)
        master_layout.setContentsMargins(12, 8, 12, 8)
        master_layout.setSpacing(10)
        master_label_col = QVBoxLayout()
        master_label = QLabel("COR PRINCIPAL / BASE DO TEMA")
        master_label.setStyleSheet(f"color: {C.TEXT}; font-weight: bold; background: transparent;")
        master_hint = QLabel("Ex.: preto → painéis cinza-escuros + textos brancos")
        master_hint.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent; font-size: 8px;")
        master_label_col.addWidget(master_label)
        master_label_col.addWidget(master_hint)
        master_layout.addLayout(master_label_col, 1)

        self.master_tower = PaletteColorTower(self._base_color, master_box)
        self.master_tower.color_changed.connect(self._master_tower_changed)
        master_layout.addWidget(self.master_tower)

        self.master_hex = QLineEdit(self._base_color)
        self.master_hex.setMaxLength(7)
        self.master_hex.setFixedWidth(90)
        self.master_hex.setFixedHeight(29)
        self.master_hex.setPlaceholderText("#RRGGBB")
        self.master_hex.setStyleSheet(
            f"QLineEdit {{ background: {C.DARK}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 3px; }}"
        )
        self.master_hex.editingFinished.connect(self._master_hex_changed)
        master_layout.addWidget(self.master_hex)

        self.master_choose = QPushButton("ESCOLHER COR")
        self.master_choose.setFixedHeight(29)
        self.master_choose.clicked.connect(self._choose_master_color)
        master_layout.addWidget(self.master_choose)

        self.generate_btn = QPushButton("GERAR COMBINAÇÃO")
        self.generate_btn.setFixedHeight(32)
        self.generate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.generate_btn.clicked.connect(self._generate_harmony)
        self.generate_btn.setStyleSheet(
            f"QPushButton {{ background: {C.PRI_GHO}; color: {C.TEXT}; "
            f"border: 1px solid {C.PRI_DIM}; border-radius: 4px; padding: 0 10px; font-weight: bold; }}"
            f"QPushButton:hover {{ border-color: {C.PRI}; }}"
        )
        master_layout.addWidget(self.generate_btn)
        outer.addWidget(master_box)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet(
            f"QScrollArea {{ background: transparent; border: none; }} "
            f"QScrollBar:vertical {{ background: {C.PANEL}; width: 9px; }} "
            f"QScrollBar::handle:vertical {{ background: {C.BORDER_B}; border-radius: 4px; min-height: 24px; }}"
        )
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        grid = QGridLayout(content)
        grid.setContentsMargins(4, 4, 4, 4)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.cards: dict[str, PaletteColorCard] = {}
        for index, key in enumerate(_PALETTE_KEYS):
            card = PaletteColorCard(key, self._working[key], content)
            card.color_changed.connect(self._on_color_changed)
            self.cards[key] = card
            grid.addWidget(card, index // 4, index % 4)
        self.scroll.setWidget(content)
        outer.addWidget(self.scroll, 1)

        buttons = QHBoxLayout()
        self.default_btn = QPushButton("PRETO E BRANCO — PADRÃO")
        self.default_btn.clicked.connect(self._restore_default)
        buttons.addWidget(self.default_btn)
        buttons.addStretch(1)
        cancel = QPushButton("CANCELAR")
        cancel.clicked.connect(self._cancel)
        buttons.addWidget(cancel)
        save = QPushButton("SALVAR PALETA")
        save.clicked.connect(self._save)
        buttons.addWidget(save)
        for button in (self.default_btn, cancel, save, self.master_choose):
            button.setFixedHeight(32 if button is not self.master_choose else 29)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet(
                f"QPushButton {{ background: {C.PANEL}; color: {C.TEXT}; "
                f"border: 1px solid {C.BORDER}; border-radius: 4px; padding: 0 10px; }}"
                f"QPushButton:hover {{ border-color: {C.PRI}; }}"
            )
        outer.addLayout(buttons)

    def palette(self) -> dict[str, str]:
        return dict(self._working)

    def _emit_preview(self):
        if callable(self.on_preview):
            self.on_preview(dict(self._working), self._base_color)

    def _master_tower_changed(self, color: str):
        candidate = QColor(color)
        if not candidate.isValid():
            return
        self._base_color = candidate.name().lower()
        self.master_hex.blockSignals(True)
        self.master_hex.setText(self._base_color)
        self.master_hex.blockSignals(False)

    def _master_hex_changed(self):
        candidate = QColor(self.master_hex.text().strip())
        if candidate.isValid():
            self._base_color = candidate.name().lower()
            self.master_tower.set_color(self._base_color)
            self.master_hex.setText(self._base_color)
        else:
            self.master_hex.setText(self._base_color)

    def _choose_master_color(self):
        selected = QColorDialog.getColor(QColor(self._base_color), self, "Escolher cor principal do tema")
        if selected.isValid():
            self._base_color = selected.name().lower()
            self.master_tower.set_color(self._base_color)
            self.master_hex.setText(self._base_color)

    def _generate_harmony(self):
        self._master_hex_changed()
        self._working = generate_harmonized_palette(self._base_color)
        for key, card in self.cards.items():
            card.set_color(self._working[key])
        self._emit_preview()

    def _on_color_changed(self, key: str, value: str):
        self._working[key] = value
        self._emit_preview()

    def _restore_default(self):
        self._base_color = "#000000"
        self._working = dict(DEFAULT_UI_PALETTE)
        self.master_tower.set_color(self._base_color)
        self.master_hex.setText(self._base_color)
        for key, card in self.cards.items():
            card.set_color(self._working[key])
        self._emit_preview()

    def _cancel(self):
        if callable(self.on_preview):
            self.on_preview(dict(self._initial), self._initial_base_color)
        self.hide()

    def _save(self):
        self.saved.emit(dict(self._working), self._base_color)
        self.hide()


class CustomizeOverlay(QWidget):
    """Floating overlay — change assistant name, user name, UI colour and voice."""

    saved = pyqtSignal(str, str, str, str)   # assistant_name, user_name, legacy primary colour, voice
    palette_requested = pyqtSignal()
    _OW, _OH = 400, 588

    def __init__(self, assistant_name="J.A.R.V.I.S.", user_name="",
                 ui_color=DEFAULT_UI_COLOR, voice="", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            CustomizeOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 18, 24, 18)
        lay.setSpacing(8)

        def _lbl(txt, fs=9, bold=False, color=C.PRI, align=Qt.AlignmentFlag.AlignCenter):
            w = QLabel(txt); w.setAlignment(align)
            w.setFont(QFont("Courier New", fs,
                            QFont.Weight.Bold if bold else QFont.Weight.Normal))
            w.setStyleSheet(f"color: {color}; background: transparent;")
            return w

        _fs = (f"QLineEdit {{ background: {C.DARK}; color: {C.TEXT}; "
               f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 4px 8px; }}"
               f"QLineEdit:focus {{ border: 1px solid {C.PRI}; }}")

        lay.addWidget(_lbl("⚙  PERSONALIZAR ASSISTENTE", 12, True))
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        lay.addWidget(sep)

        lay.addWidget(_lbl("NOME DO ASSISTENTE", 8, color=C.TEXT_DIM,
                            align=Qt.AlignmentFlag.AlignLeft))
        self._name_input = QLineEdit(assistant_name)
        self._name_input.setFont(QFont("Courier New", 10))
        self._name_input.setFixedHeight(32)
        self._name_input.setStyleSheet(_fs)
        lay.addWidget(self._name_input)

        lay.addSpacing(4)
        lay.addWidget(_lbl("SEU NOME  (em branco para tratamento padrão)", 8,
                            color=C.TEXT_DIM, align=Qt.AlignmentFlag.AlignLeft))
        self._user_input = QLineEdit(user_name)
        self._user_input.setPlaceholderText("ex.: Tony   (em branco: automático)")
        self._user_input.setFont(QFont("Courier New", 10))
        self._user_input.setFixedHeight(32)
        self._user_input.setStyleSheet(_fs)
        lay.addWidget(self._user_input)

        # ── Assistant voice — Gemini prebuilt voices ─────────────────────────
        # Names are language-neutral proper nouns, so the row reads the same in
        # every locale. Selecting one and applying rebuilds the Live session.
        from memory.config_manager import AVAILABLE_VOICES, DEFAULT_VOICE
        lay.addSpacing(4)
        lay.addWidget(_lbl("VOZ DO ASSISTENTE", 8, color=C.TEXT_DIM,
                            align=Qt.AlignmentFlag.AlignLeft))
        self._sel_voice   = (voice or DEFAULT_VOICE)
        if self._sel_voice not in AVAILABLE_VOICES:
            self._sel_voice = DEFAULT_VOICE
        self._voice_btns: dict[str, QPushButton] = {}
        voice_row = QHBoxLayout(); voice_row.setSpacing(4)
        for _v in AVAILABLE_VOICES:
            b = QPushButton(_v)
            b.setCheckable(True)
            b.setFixedHeight(28)
            b.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, name=_v: self._on_voice_pick(name))
            self._voice_btns[_v] = b
            voice_row.addWidget(b)
        lay.addLayout(voice_row)
        self._refresh_voice_btns()

        # ── Full palette editor ──────────────────────────────────────────────
        lay.addSpacing(6)
        lay.addWidget(_lbl("CORES DA INTERFACE — PALETA COMPLETA", 8, color=C.TEXT_DIM,
                            align=Qt.AlignmentFlag.AlignLeft))
        palette_btn = QPushButton("▦  EDITAR TODAS AS CORES / TORRES VERTICAIS")
        palette_btn.setFixedHeight(38)
        palette_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        palette_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        palette_btn.setStyleSheet(f"""
            QPushButton {{ background: {C.PANEL}; color: {C.TEXT};
                border: 1px solid {C.BORDER_B}; border-radius: 4px; }}
            QPushButton:hover {{ background: {C.PANEL2}; border-color: {C.PRI}; }}
        """)
        palette_btn.clicked.connect(self.palette_requested.emit)
        lay.addWidget(palette_btn)
        self._initial_color = (ui_color or DEFAULT_UI_COLOR).strip().lower()
        self._sel_color = self._initial_color
        lay.addWidget(_lbl("Padrão: preto e branco. Cada cor pode ser ajustada separadamente.", 7,
                            color=C.TEXT_DIM, align=Qt.AlignmentFlag.AlignLeft))

        lay.addSpacing(6)
        btn_row = QHBoxLayout(); btn_row.setSpacing(8)

        save_btn = QPushButton("▸  APLICAR ALTERAÇÕES")
        save_btn.setFixedHeight(34)
        save_btn.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 3px;
            }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border: 1px solid {C.PRI}; }}
        """)
        save_btn.clicked.connect(self._save)
        btn_row.addWidget(save_btn)

        cancel_btn = QPushButton("CANCELAR")
        cancel_btn.setFixedHeight(34)
        cancel_btn.setFont(QFont("Courier New", 9))
        cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_BAD};
                border: 1px solid {C.BORDER}; border-radius: 3px;
            }}
            QPushButton:hover {{ color: {C.TEXT_BAD}; border-color: {C.BORDER_B}; }}
        """)
        cancel_btn.clicked.connect(self._cancel)
        btn_row.addWidget(cancel_btn)
        lay.addLayout(btn_row)

    # ── voice selection ──────────────────────────────────────────────────────
    def _on_voice_pick(self, name: str):
        self._sel_voice = name
        self._refresh_voice_btns()

    def _refresh_voice_btns(self):
        """Highlight the selected voice pill; dim the rest."""
        for name, b in self._voice_btns.items():
            on = (name == self._sel_voice)
            b.setChecked(on)
            if on:
                b.setStyleSheet(f"""
                    QPushButton {{ background: {C.PRI_GHO}; color: {C.PRI};
                        border: 1px solid {C.PRI}; border-radius: 3px; }}
                """)
            else:
                b.setStyleSheet(f"""
                    QPushButton {{ background: transparent; color: {C.TEXT_MED};
                        border: 1px solid {C.BORDER}; border-radius: 3px; }}
                    QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
                """)

    # ── completion ───────────────────────────────────────────────────────────
    def _cancel(self):
        self.hide()

    def _save(self):
        name = self._name_input.text().strip() or "J.A.R.V.I.S."
        user = self._user_input.text().strip()
        # The complete colour palette is saved by PaletteEditorOverlay.
        self.saved.emit(name, user, self._sel_color or DEFAULT_UI_COLOR, self._sel_voice)
        self.hide()


class PluginManagerOverlay(QWidget):
    """Floating overlay — lists discovered plugins with per-plugin ATIVADO/DESATIVADO toggles."""

    _OW = 420

    def __init__(self, plugins: list[dict], parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            PluginManagerOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._OW)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(6)

        hdr = QLabel("◇  GERENCIAR PLUGINS")
        hdr.setFont(QFont("Courier New", 12, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        lay.addWidget(hdr)
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        lay.addWidget(sep)

        if not plugins:
            empty = QLabel("Nenhum plugin encontrado na pasta /plugins.")
            empty.setFont(QFont("Courier New", 8))
            empty.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            lay.addWidget(empty)

        for p in plugins:
            lay.addLayout(self._build_row(p))

        lay.addSpacing(4)
        close_btn = QPushButton("FECHAR")
        close_btn.setFixedHeight(30)
        close_btn.setFont(QFont("Courier New", 9))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 3px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        close_btn.clicked.connect(self.hide)
        lay.addWidget(close_btn)
        self.adjustSize()

    def _build_row(self, p: dict) -> QHBoxLayout:
        row = QHBoxLayout(); row.setSpacing(6)

        label_text = p["name"] if p["valid"] else f"{p['name']}  (⚠ {p['file']})"
        lbl = QLabel(label_text)
        lbl.setFont(QFont("Courier New", 8))
        lbl.setStyleSheet(f"color: {C.TEXT if p['valid'] else C.TEXT_DIM}; background: transparent;")
        lbl.setToolTip(p["description"] if p["valid"] else p["error"])
        lbl.setWordWrap(False)
        row.addWidget(lbl, stretch=1)

        btn = QPushButton()
        btn.setFixedSize(72, 24)
        btn.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        if not p["valid"]:
            btn.setText("COM ERRO")
            btn.setEnabled(False)
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                }}
            """)
        else:
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._style_toggle(btn, p["enabled"])
            btn.clicked.connect(lambda _, name=p["name"], b=btn: self._toggle(name, b))
        row.addWidget(btn)
        return row

    def _style_toggle(self, btn: QPushButton, enabled: bool):
        if enabled:
            btn.setText("ATIVADO")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PRI_GHO}; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 3px;
                }}
                QPushButton:hover {{ background: {C.PANEL2}; }}
            """)
        else:
            btn.setText("DESATIVADO")
            btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                }}
                QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
            """)

    def _toggle(self, name: str, btn: QPushButton):
        from memory.config_manager import get_plugin_enabled, save_plugin_enabled
        new_val = not get_plugin_enabled(name)
        save_plugin_enabled(name, new_val)
        self._style_toggle(btn, new_val)


class _HudOverlay(QWidget):
    """Base for the floating panels placed by hand over the HUD.

    They are children of the central widget but sit in no layout, so Qt never
    invalidates the region they occupy when they hide or shrink: the HUD keeps
    painting around them and their last frame stays on screen as a ghost. Any
    overlay positioned with _centre_overlay needs this."""

    def hideEvent(self, e):
        p = self.parentWidget()
        if p is not None:
            # Repaint exactly what we were covering, before we stop covering it.
            p.update(self.geometry())
        super().hideEvent(e)

    def closeEvent(self, e):
        p = self.parentWidget()
        if p is not None:
            p.update(self.geometry())
        super().closeEvent(e)


class ConfirmBanner(_HudOverlay):
    """The gate in front of an action that cannot be taken back.

    The old confirmation was a tool parameter the model filled in itself, which
    means it confirmed its own shutdown requests. This is the interface asking,
    and the answer travels from a human finger to core/confirm.py without the
    model in the loop. Nothing blocks while it is up: the assistant keeps
    talking, so this costs no latency — unlike the old gate, which spent two
    tool round trips on every power command."""

    answered = pyqtSignal(bool)
    _OW = 430

    def __init__(self, title: str, detail: str, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            ConfirmBanner {{
                background: {C.DARK};
                border: 1px solid {C.ACC};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._OW)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)

        hdr = QLabel("⚠  CONFIRMAR")
        hdr.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.ACC}; background: transparent;")
        lay.addWidget(hdr)

        ttl = QLabel(title)
        ttl.setWordWrap(True)
        ttl.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
        ttl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
        lay.addWidget(ttl)

        if detail:
            dtl = QLabel(detail)
            dtl.setWordWrap(True)
            dtl.setFont(QFont("Courier New", 8))
            dtl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
            lay.addWidget(dtl)

        row = QHBoxLayout(); row.setSpacing(8)

        yes = QPushButton("▸  CONFIRMAR")
        yes.setFixedHeight(32)
        yes.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        yes.setCursor(Qt.CursorShape.PointingHandCursor)
        yes.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.ACC};
                border: 1px solid {C.ACC}; border-radius: 3px; }}
            QPushButton:hover {{ background: {C.PRI_GHO}; }}
        """)
        yes.clicked.connect(lambda: self.answered.emit(True))
        row.addWidget(yes)

        no = QPushButton("CANCELAR")
        no.setFixedHeight(32)
        no.setFont(QFont("Courier New", 9))
        no.setCursor(Qt.CursorShape.PointingHandCursor)
        no.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_BAD};
                border: 1px solid {C.BORDER}; border-radius: 3px; }}
            QPushButton:hover {{ color: {C.TEXT_BAD}; border-color: {C.BORDER_B}; }}
        """)
        no.clicked.connect(lambda: self.answered.emit(False))
        row.addWidget(no)
        lay.addLayout(row)

        # Default focus on CANCELAR: if someone hits Enter without reading, the
        # safe answer wins.
        no.setDefault(True)
        no.setFocus()


class PasswordPromptOverlay(_HudOverlay):
    """Overlay nativo da UI pedindo a senha mestra (fluxo de compras / ações sensíveis).

    Substitui o QInputDialog genérico por um painel no estilo J.A.R.V.I.S.,
    com título, detalhe (produto/loja/orçamento) e campo mascarado.
    """

    submitted = pyqtSignal(str)   # senha digitada ("" se cancelar)
    _OW = 460

    def __init__(self, title: str = "", detail: str = "", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            PasswordPromptOverlay {{
                background: {C.DARK};
                border: 1px solid {C.ACC};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._OW)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)

        hdr = QLabel("🔐  AUTENTICAÇÃO")
        hdr.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.ACC}; background: transparent;")
        lay.addWidget(hdr)

        ttl = QLabel(title or "Digite a senha mestra para autorizar esta ação")
        ttl.setWordWrap(True)
        ttl.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
        ttl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
        lay.addWidget(ttl)

        if detail:
            dtl = QLabel(detail)
            dtl.setWordWrap(True)
            dtl.setFont(QFont("Courier New", 8))
            dtl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
            lay.addWidget(dtl)

        self._input = QLineEdit()
        self._input.setEchoMode(QLineEdit.EchoMode.Password)
        self._input.setPlaceholderText("senha mestra")
        self._input.setFixedHeight(34)
        self._input.setFont(QFont("Courier New", 10))
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.PANEL2};
                color: {C.TEXT};
                border: 1px solid {C.BORDER};
                border-radius: 3px;
                padding: 4px 10px;
            }}
            QLineEdit:focus {{ border-color: {C.ACC}; }}
        """)
        lay.addWidget(self._input)

        self._status = QLabel("")
        self._status.setFont(QFont("Courier New", 8))
        self._status.setStyleSheet(f"color: {C.TEXT_BAD}; background: transparent;")
        lay.addWidget(self._status)

        row = QHBoxLayout()
        row.setSpacing(8)

        ok = QPushButton("▸  CONFIRMAR")
        ok.setFixedHeight(32)
        ok.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.ACC};
                border: 1px solid {C.ACC}; border-radius: 3px; }}
            QPushButton:hover {{ background: {C.PRI_GHO}; }}
        """)
        ok.clicked.connect(self._on_ok)
        row.addWidget(ok)

        cancel = QPushButton("CANCELAR")
        cancel.setFixedHeight(32)
        cancel.setFont(QFont("Courier New", 9))
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_BAD};
                border: 1px solid {C.BORDER}; border-radius: 3px; }}
            QPushButton:hover {{ border-color: {C.BORDER_B}; }}
        """)
        cancel.clicked.connect(self._on_cancel)
        row.addWidget(cancel)
        lay.addLayout(row)

        self._input.returnPressed.connect(self._on_ok)
        self._input.setFocus()

    def _on_ok(self):
        val = (self._input.text() or "").strip()
        if not val:
            self._status.setText("Digite a senha para continuar.")
            return
        self.submitted.emit(val)

    def _on_cancel(self):
        self.submitted.emit("")


class StartupPasswordOverlay(_HudOverlay):
    """Startup gate with separate text, local voice and cancel choices."""

    answered = pyqtSignal(object)
    _OW = 480

    def __init__(self, title: str = "", detail: str = "", parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            StartupPasswordOverlay {{
                background: {C.DARK};
                border: 1px solid {C.ACC};
                border-radius: 7px;
            }}
        """)
        self.setFixedWidth(self._OW)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(9)

        header = QLabel("🔐  LIBERAÇÃO DO J.A.R.V.I.S.")
        header.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        header.setStyleSheet(f"color: {C.ACC}; background: transparent;")
        layout.addWidget(header)

        title_label = QLabel(title or "Digite a senha mestra para iniciar")
        title_label.setWordWrap(True)
        title_label.setFont(QFont("Courier New", 10, QFont.Weight.Bold))
        title_label.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
        layout.addWidget(title_label)

        if detail:
            detail_label = QLabel(detail)
            detail_label.setWordWrap(True)
            detail_label.setFont(QFont("Courier New", 8))
            detail_label.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
            layout.addWidget(detail_label)

        self._input = QLineEdit()
        self._input.setEchoMode(QLineEdit.EchoMode.Password)
        self._input.setPlaceholderText("senha mestra")
        self._input.setFixedHeight(36)
        self._input.setFont(QFont("Courier New", 10))
        self._input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.PANEL2}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 4px;
                padding: 5px 10px;
            }}
            QLineEdit:focus {{ border-color: {C.ACC}; }}
        """)
        layout.addWidget(self._input)

        self._status = QLabel("A inicialização permanece bloqueada até a validação.")
        self._status.setWordWrap(True)
        self._status.setFont(QFont("Courier New", 8))
        self._status.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        layout.addWidget(self._status)

        row = QHBoxLayout()
        row.setSpacing(8)

        confirm = QPushButton("▸  CONFIRMAR")
        confirm.setFixedHeight(34)
        confirm.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        confirm.setCursor(Qt.CursorShape.PointingHandCursor)
        confirm.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.ACC};
                border: 1px solid {C.ACC}; border-radius: 4px; padding: 0 9px; }}
            QPushButton:hover {{ background: {C.PRI_GHO}; }}
        """)
        confirm.clicked.connect(self._submit_text)
        row.addWidget(confirm)

        voice = QPushButton("FALAR SENHA")
        voice.setFixedHeight(34)
        voice.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        voice.setCursor(Qt.CursorShape.PointingHandCursor)
        voice.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT};
                border: 1px solid {C.BORDER_B}; border-radius: 4px; padding: 0 9px; }}
            QPushButton:hover {{ border-color: {C.ACC}; }}
        """)
        voice.clicked.connect(lambda: self.answered.emit({"mode": "voice", "password": ""}))
        row.addWidget(voice)

        cancel = QPushButton("CANCELAR")
        cancel.setFixedHeight(34)
        cancel.setFont(QFont("Courier New", 9))
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_BAD};
                border: 1px solid {C.BORDER}; border-radius: 4px; padding: 0 9px; }}
            QPushButton:hover {{ border-color: {C.TEXT_BAD}; }}
        """)
        cancel.clicked.connect(lambda: self.answered.emit({"mode": "cancel", "password": ""}))
        row.addWidget(cancel)
        layout.addLayout(row)

        self._input.returnPressed.connect(self._submit_text)
        self._input.setFocus()

    def _submit_text(self):
        password = (self._input.text() or "").strip()
        if not password:
            self._status.setText("Digite a senha ou escolha FALAR SENHA.")
            return
        self.answered.emit({"mode": "text", "password": password})


class UpdateReviewOverlay(_HudOverlay):
    """Show a ZIP's changed files and textual diffs before a human approves it."""

    answered = pyqtSignal(bool)

    _GROUPS = {
        "actions": "AÇÕES",
        "core": "NÚCLEO",
        "dashboard": "PAINEL WEB",
        "memory": "CÓDIGO DA MEMÓRIA",
        "plugins": "PLUGINS",
        "__root__": "ARQUIVOS PRINCIPAIS",
    }

    def __init__(self, summary: str, files: list[dict], parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            UpdateReviewOverlay {{
            background: {C.DARK};
                border: 1px solid {C.PRI};
                border-radius: 6px;
            }}
            QListWidget {{
                background: {C.DARK}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                padding: 3px;
            }}
            QListWidget::item {{ padding: 5px 4px; }}
            QListWidget::item:selected {{ background: {C.PRI_GHO}; color: {C.WHITE}; }}
            QTextEdit {{
                background: {C.DARK}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                padding: 7px; selection-background-color: {C.PRI_GHO};
            }}
        """)
        self.setMinimumSize(660, 420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        header = QLabel("REVISAR ATUALIZAÇÃO")
        header.setFont(QFont("Courier New", 12, QFont.Weight.Bold))
        header.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        lay.addWidget(header)

        self._summary = QLabel(summary)
        self._summary.setWordWrap(True)
        self._summary.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        self._summary.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        lay.addWidget(self._summary)

        note = QLabel(
            "Selecione um arquivo para ver o diff. Após sua autorização, os arquivos .py "
            "serão compilados em memória (sem execução); se houver erro, a instalação será cancelada."
        )
        note.setWordWrap(True)
        note.setFont(QFont("Courier New", 8))
        note.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        lay.addWidget(note)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        self._files = QListWidget()
        self._files.setMinimumWidth(280)
        self._files.setStyleSheet(f"""
            QListWidget {{
                background: {C.DARK}; color: {C.TEXT};
                border: 1px solid {C.BORDER}; border-radius: 3px;
            }}
            QListWidget::item {{ padding: 5px 4px; }}
            QListWidget::item:selected {{ background: {C.PRI_GHO}; color: {C.WHITE}; }}
        """)
        self._diff = QTextEdit()
        self._diff.setReadOnly(True)
        self._diff.setFont(QFont("Courier New", 8))
        split.addWidget(self._files)
        split.addWidget(self._diff)
        split.setSizes([310, 430])
        lay.addWidget(split, stretch=1)

        grouped: dict[str, list[dict]] = {}
        for entry in files:
            path = str(entry.get("path", ""))
            first = path.split("/", 1)[0].lower() if "/" in path else "__root__"
            grouped.setdefault(first, []).append(entry)

        for group in sorted(grouped, key=lambda key: (key == "__root__", key)):
            title = self._GROUPS.get(group, group.upper())
            heading = QListWidgetItem(title)
            heading.setForeground(QColor(C.PRI))
            heading.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
            heading.setFlags(Qt.ItemFlag.NoItemFlags)
            self._files.addItem(heading)
            for entry in grouped[group]:
                kind = str(entry.get("kind", "alterado"))
                label = {"novo": "NOVO", "alterado": "ALTERADO", "igual": "SEM MUDANÇA"}.get(kind, kind.upper())
                if entry.get("diff_kind") == "text":
                    stats = f"+{int(entry.get('added_lines', 0))}/−{int(entry.get('removed_lines', 0))} linhas"
                else:
                    stats = f"{int(entry.get('new_bytes', 0))} bytes"
                item = QListWidgetItem(f"{label} · {entry.get('path', '')} · {stats}")
                item.setData(Qt.ItemDataRole.UserRole, entry)
                item.setToolTip(str(entry.get("path", "")))
                color = {"novo": C.GREEN, "alterado": C.ACC2, "igual": C.TEXT_DIM}.get(kind, C.TEXT)
                item.setForeground(QColor(color))
                self._files.addItem(item)

        self._files.currentItemChanged.connect(self._show_selected_diff)
        self._select_first_file()

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("CANCELAR")
        install = QPushButton("COMPILAR, FAZER BACKUP E INSTALAR")
        for button in (cancel, install):
            button.setFixedHeight(34)
            button.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(f"""
            QPushButton {{ color: {C.TEXT_BAD}; background: transparent;
                border: 1px solid {C.BORDER}; border-radius: 3px; padding: 0 12px; }}
            QPushButton:hover {{ color: {C.TEXT_BAD}; border-color: {C.BORDER_B}; }}
        """)
        install.setStyleSheet(f"""
            QPushButton {{ color: {C.ACC}; background: transparent;
                border: 1px solid {C.ACC}; border-radius: 3px; padding: 0 12px; }}
            QPushButton:hover {{ background: {C.PRI_GHO}; }}
        """)
        cancel.clicked.connect(lambda: self.answered.emit(False))
        install.clicked.connect(lambda: self.answered.emit(True))
        cancel.setDefault(True)
        cancel.setFocus()
        buttons.addWidget(cancel)
        buttons.addWidget(install)
        lay.addLayout(buttons)

    def _select_first_file(self):
        for index in range(self._files.count()):
            item = self._files.item(index)
            if item.data(Qt.ItemDataRole.UserRole) is not None:
                self._files.setCurrentItem(item)
                return

    def _show_selected_diff(self, current, _previous=None):
        entry = current.data(Qt.ItemDataRole.UserRole) if current else None
        if not isinstance(entry, dict):
            return
        details = [
            f"Arquivo: {entry.get('path', '')}",
            f"Tipo: {entry.get('kind', 'alterado')}",
            f"Tamanho atual: {entry.get('old_bytes', 0)} bytes",
            f"Tamanho no ZIP: {entry.get('new_bytes', 0)} bytes",
            "",
            str(entry.get("diff", "Diff indisponível.")),
        ]
        self._diff.setPlainText("\n".join(details))
        self._diff.moveCursor(self._diff.textCursor().MoveOperation.Start)


class AudioDeviceOverlay(_HudOverlay):
    """Choose which microphone JARVIS listens to and which speakers it uses.

    Both audio streams used to open with no `device=` at all, so they always
    took the OS default — which on Windows moves by itself the moment a headset
    is plugged in. 'JARVIS can't hear me' is usually 'JARVIS is listening to the
    webcam'."""

    picked = pyqtSignal()      # emitted after Apply, when something changed
    _OW = 460

    def __init__(self, parent=None):
        super().__init__(parent)
        from core.audio_devices import list_devices, DEFAULT_LABEL
        from memory.config_manager import get_input_device, get_output_device

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            AudioDeviceOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._OW)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(6)

        hdr = QLabel("♫  DISPOSITIVOS DE ÁUDIO")
        hdr.setFont(QFont("Courier New", 12, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        lay.addWidget(hdr)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        lay.addWidget(sep)

        _combo_css = (
            f"QComboBox {{ background: {C.DARK}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 4px 8px; }}"
            f"QComboBox:hover {{ border-color: {C.BORDER_B}; }}"
            f"QComboBox QAbstractItemView {{ background: {C.DARK}; color: {C.TEXT}; "
            f"selection-background-color: {C.PRI_GHO}; border: 1px solid {C.BORDER}; }}"
        )

        def _row(label: str, kind: str, current: str) -> QComboBox:
            cap = QLabel(label)
            cap.setFont(QFont("Courier New", 8))
            cap.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            lay.addWidget(cap)

            box = QComboBox()
            box.setFont(QFont("Courier New", 9))
            box.setFixedHeight(30)
            box.setStyleSheet(_combo_css)
            # The list is served from a cache warmed on a background thread at
            # startup, so opening this panel never blocks the Qt thread on the
            # host audio API.
            box.addItem(DEFAULT_LABEL, "")
            for name in list_devices(kind):
                box.addItem(name, name)
            idx = box.findData(current) if current else 0
            box.setCurrentIndex(idx if idx >= 0 else 0)
            if current and idx < 0:
                # Saved device is not plugged in right now. Show it rather than
                # silently resetting the user's choice to default.
                box.addItem(f"{current}  (not connected)", current)
                box.setCurrentIndex(box.count() - 1)
            lay.addWidget(box)
            return box

        self._in_box  = _row("MICROFONE — por onde o JARVIS escuta",
                             "input", get_input_device())
        lay.addSpacing(4)
        self._out_box = _row("ALTO-FALANTES — por onde o JARVIS fala",
                             "output", get_output_device())

        # Digital microphone gain. Applied live to each incoming PCM block, so
        # changing it does not interrupt or reconnect the Gemini Live session.
        from core import audio_devices as _audio_devices
        gain_now = _audio_devices.get_input_gain_percent()
        gain_cap = QLabel("GANHO DO MICROFONE — salvo automaticamente")
        gain_cap.setFont(QFont("Courier New", 8))
        gain_cap.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addSpacing(6)
        lay.addWidget(gain_cap)

        gain_row = QHBoxLayout(); gain_row.setSpacing(7)
        self._gain_minus = QPushButton("−")
        self._gain_plus = QPushButton("+")
        for _btn in (self._gain_minus, self._gain_plus):
            _btn.setFixedSize(30, 26)
            _btn.setCursor(Qt.CursorShape.PointingHandCursor)
            _btn.setStyleSheet(
                f"QPushButton {{ background: {C.DARK}; color: {C.PRI}; "
                f"border: 1px solid {C.BORDER}; border-radius: 3px; }}"
                f"QPushButton:hover {{ border-color: {C.PRI}; "
                f"background: {C.PRI_GHO}; }}"
            )

        self._gain = QSlider(Qt.Orientation.Horizontal)
        self._gain.setRange(0, 200)
        self._gain.setSingleStep(5)
        self._gain.setPageStep(10)
        self._gain.setValue(gain_now)
        self._gain.setFixedHeight(22)
        self._gain.setToolTip("0% = mudo; 100% = nível original; 200% = amplificação 2x com limitador suave")
        self._gain.setStyleSheet(
            f"QSlider::groove:horizontal {{ background: {C.DARK}; height: 4px; "
            f"border: 1px solid {C.BORDER}; border-radius: 2px; }}"
            f"QSlider::sub-page:horizontal {{ background: {C.PRI_DIM}; border-radius: 2px; }}"
            f"QSlider::handle:horizontal {{ background: {C.PRI}; width: 11px; "
            f"margin: -5px 0; border-radius: 5px; }}"
        )
        self._gain_lbl = QLabel(f"{gain_now}%")
        self._gain_lbl.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._gain_lbl.setFixedWidth(42)
        self._gain_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._gain_lbl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
        gain_row.addWidget(self._gain_minus)
        gain_row.addWidget(self._gain, 1)
        gain_row.addWidget(self._gain_plus)
        gain_row.addWidget(self._gain_lbl)
        lay.addLayout(gain_row)

        gain_note = QLabel("0% mudo   ·   100% original   ·   200% amplificação máxima")
        gain_note.setFont(QFont("Courier New", 7))
        gain_note.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addWidget(gain_note)

        self._mic_meter_lbl = QLabel("NÍVEL DO MICROFONE: aguardando áudio")
        self._mic_meter_lbl.setFont(QFont("Courier New", 7))
        self._mic_meter_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addSpacing(3)
        lay.addWidget(self._mic_meter_lbl)
        self._mic_meter = QProgressBar()
        self._mic_meter.setRange(0, 100)
        self._mic_meter.setValue(0)
        self._mic_meter.setTextVisible(False)
        self._mic_meter.setFixedHeight(9)
        self._mic_meter.setStyleSheet(
            f"QProgressBar {{ background: {C.DARK}; border: 1px solid {C.BORDER}; "
            f"border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background: {C.GREEN}; border-radius: 2px; }}"
        )
        lay.addWidget(self._mic_meter)

        self._gain.valueChanged.connect(self._on_input_gain_changed)
        self._gain.sliderReleased.connect(self._save_input_gain)
        self._gain_minus.clicked.connect(lambda: self._step_input_gain(-10))
        self._gain_plus.clicked.connect(lambda: self._step_input_gain(10))
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(80)
        self._meter_timer.timeout.connect(self._refresh_input_meter)
        self._meter_timer.start()

        # Volume do dispositivo de saída selecionado
        _vol_now = None
        try:
            from core.audio_devices import get_output_volume
            _vol_now = get_output_volume(self._out_box.currentData() or "")
        except Exception:
            pass

        if _vol_now is not None:
            vcap = QLabel("VOLUME DE SAÍDA")
            vcap.setFont(QFont("Courier New", 8))
            vcap.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            lay.addSpacing(4)
            lay.addWidget(vcap)

            vrow = QHBoxLayout(); vrow.setSpacing(8)
            self._vol = QSlider(Qt.Orientation.Horizontal)
            self._vol.setRange(0, 100)
            self._vol.setValue(int(_vol_now))
            self._vol.setFixedHeight(22)
            self._vol.setStyleSheet(
                f"QSlider::groove:horizontal {{ background: {C.DARK}; height: 4px; "
                f"border: 1px solid {C.BORDER}; border-radius: 2px; }}"
                f"QSlider::sub-page:horizontal {{ background: {C.PRI_DIM}; "
                f"border-radius: 2px; }}"
                f"QSlider::handle:horizontal {{ background: {C.PRI}; width: 10px; "
                f"margin: -5px 0; border-radius: 5px; }}")
            self._vol_lbl = QLabel(f"{int(_vol_now)}%")
            self._vol_lbl.setFont(QFont("Courier New", 8))
            self._vol_lbl.setFixedWidth(40)
            self._vol_lbl.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
            vrow.addWidget(self._vol, 1)
            vrow.addWidget(self._vol_lbl)
            lay.addLayout(vrow)

            self._vol.valueChanged.connect(
                lambda v: self._vol_lbl.setText(f"{v}%"))
            self._vol.sliderReleased.connect(self._apply_volume)
            self._out_box.currentIndexChanged.connect(
                lambda _i: self._volume_follows_device())

        note = QLabel("Aplicar reconecta a sessão e mantém a conversa.")

        note.setWordWrap(True)
        note.setFont(QFont("Courier New", 7))
        note.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        lay.addSpacing(6)
        lay.addWidget(note)

        row = QHBoxLayout(); row.setSpacing(8)
        ok = QPushButton("▸  APLICAR")
        ok.setFixedHeight(32)
        ok.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        ok.setCursor(Qt.CursorShape.PointingHandCursor)
        ok.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 3px; }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border-color: {C.PRI}; }}
        """)
        ok.clicked.connect(self._apply)
        row.addWidget(ok)

        cancel = QPushButton("FECHAR")
        cancel.setFixedHeight(32)
        cancel.setFont(QFont("Courier New", 9))
        cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        cancel.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 3px; }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        cancel.clicked.connect(self.hide)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _apply(self):
        from memory.config_manager import (
            get_input_device, get_output_device,
            save_input_device, save_output_device,
        )
        new_in  = self._in_box.currentData()  or ""
        new_out = self._out_box.currentData() or ""
        changed = (new_in != get_input_device()) or (new_out != get_output_device())
        save_input_device(new_in)
        save_output_device(new_out)
        self._save_input_gain()
        self.hide()
        # Only rebuild the session if something actually moved — a no-op Apply
        # should not cost a reconnect.
        if changed:
            self.picked.emit()



    def _on_input_gain_changed(self, value: int):
        """Apply gain immediately to the live microphone stream."""
        value = max(0, min(200, int(value)))
        self._gain_lbl.setText(f"{value}%")
        try:
            from core import audio_devices
            audio_devices.set_input_gain_percent(value, persist=False)
        except Exception as exc:
            self._mic_meter_lbl.setText(f"ERRO AO AJUSTAR GANHO: {exc}")

    def _save_input_gain(self):
        """Persist the current gain after slider release / +/- / Apply."""
        try:
            from core import audio_devices
            value = audio_devices.set_input_gain_percent(self._gain.value(), persist=True)
            self._mic_meter_lbl.setText(f"GANHO SALVO: {value}%  ·  fale para testar")
        except Exception as exc:
            self._mic_meter_lbl.setText(f"NÃO FOI POSSÍVEL SALVAR: {exc}")

    def _step_input_gain(self, delta: int):
        self._gain.setValue(max(0, min(200, self._gain.value() + int(delta))))
        self._save_input_gain()

    def _refresh_input_meter(self):
        """Poll the thread-safe audio meter without touching Qt from audio thread."""
        try:
            from core.audio_devices import get_input_meter
            level, limited = get_input_meter()
            percent = max(0, min(100, int(round(float(level) * 100))))
            self._mic_meter.setValue(percent)
            if limited:
                self._mic_meter_lbl.setText(
                    f"{percent}%  ·  LIMITADOR ATIVO — reduza o ganho se houver distorção"
                )
                self._mic_meter_lbl.setStyleSheet(f"color: {C.ACC}; background: transparent;")
            else:
                self._mic_meter_lbl.setText(f"NÍVEL DO MICROFONE: {percent}%")
                self._mic_meter_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        except Exception:
            pass

    def hideEvent(self, event):
        timer = getattr(self, "_meter_timer", None)
        if timer is not None:
            timer.stop()
        super().hideEvent(event)

    def _apply_volume(self):
        """Define o volume de saída do sistema a partir do slider (thread separada)."""
        import threading
        value = self._vol.value()
        device = self._out_box.currentData() or ""

        def _work():
            from core import audio_devices
            if not audio_devices.set_output_volume(value, device):
                print(f"[Audio] não foi possível definir o volume de '{device}' para {value}%")

        threading.Thread(target=_work, daemon=True, name="audio-volume").start()

    def _volume_follows_device(self):
        """Atualiza o slider quando o dispositivo de saída muda."""
        if not hasattr(self, "_vol"):
            return
        try:
            from core.audio_devices import get_output_volume
            now = get_output_volume(self._out_box.currentData() or "")
        except Exception:
            now = None
        if now is None:
            return
        self._vol.blockSignals(True)
        self._vol.setValue(int(now))
        self._vol.blockSignals(False)
        self._vol_lbl.setText(f"{int(now)}%")


class MemoryOverlay(_HudOverlay):
    """Everything JARVIS has stored about you, and when it learned it.

    Memory used to be a 2200-character store that deleted its oldest entries
    when full and mentioned it only on stdout. The cap is gone; this panel is
    the other half of that change — a memory you cannot inspect is a memory you
    cannot trust, and 'delete' has to be something the person can do."""

    _OW = 520

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            MemoryOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._OW)

        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(20, 16, 20, 16)
        self._lay.setSpacing(5)
        self._rebuild()

    def _clear_layout(self):
        """Take every item out of the layout and detach it from the widget tree
        in this call.

        deleteLater() on its own is not enough: it queues destruction for the
        next event-loop pass, and until then the old rows are still children of
        this widget and still paint — which is what drew half of the previous
        panel over the new one. setParent(None) removes them from the tree now;
        deleteLater() then frees them safely."""
        while self._lay.count():
            item = self._lay.takeAt(0)
            w = item.widget()
            if w is not None:
                # hide() stops it painting in this frame; deleteLater() frees it
                # safely afterwards. setParent(None) would also stop the paint,
                # but it turns the widget into a top-level window for the moment
                # between the two calls, which is not something to leave lying
                # around inside a click handler.
                w.hide()
                w.deleteLater()
                continue
            sub = item.layout()
            if sub is not None:
                while sub.count():
                    si = sub.takeAt(0)
                    sw = si.widget()
                    if sw is not None:
                        sw.hide()
                        sw.deleteLater()
                sub.deleteLater()

    def _settle(self, before):
        """Size the panel to its content, re-centre it, and repaint what the old
        size covered.

        The re-size has to happen here rather than at the end of _rebuild
        because Qt has not polished the freshly-created children at that point,
        so the size hint it would read is the empty-layout one. Measured: a
        first adjustSize() returned 32 px for a panel whose content needed 155,
        and a second call — after the same widgets had been through the event
        loop — returned 155. So this runs twice: once now, once on the next
        turn, from _rebuild.

        The re-centre and the repaint are needed because the overlay is placed
        by hand and is in no layout: shrinking it leaves it off-centre and
        leaves its former pixels on screen, since nothing tells the parent that
        region changed. The repaint has to cover the union of the old and new
        rectangles."""
        self._lay.invalidate()
        self._lay.activate()
        self.updateGeometry()
        self.adjustSize()

        p = self.parentWidget()
        if p is None:
            self.update()
            return
        self.move(max(0, (p.width()  - self.width())  // 2),
                  max(0, (p.height() - self.height()) // 2))
        p.update(before.united(self.geometry()))
        self.update()

    def _rebuild(self):
        before = self.geometry()
        self._clear_layout()

        from memory.memory_manager import all_entries_for_ui

        hdr = QLabel("MEMÓRIA  |  O QUE O JARVIS LEMBRA")
        hdr.setFont(QFont("Courier New", 12, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        self._lay.addWidget(hdr)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        self._lay.addWidget(sep)

        rows = all_entries_for_ui()

        cap = QLabel(f"{len(rows)} informações salvas — da mais recente para a mais antiga. "
                     f"Nothing here is sent anywhere; it lives in "
                     f"memory/long_term.json on this machine.")
        cap.setWordWrap(True)
        cap.setFont(QFont("Courier New", 7))
        cap.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        self._lay.addWidget(cap)

        if not rows:
            empty = QLabel("Ainda não há itens salvos.")
            empty.setFont(QFont("Courier New", 9))
            empty.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
            self._lay.addWidget(empty)
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFixedHeight(min(420, 34 * len(rows) + 10))
            scroll.setStyleSheet(
                f"QScrollArea {{ border: 1px solid {C.BORDER}; border-radius: 3px; "
                f"background: transparent; }}"
            )
            inner = QWidget()
            ilay  = QVBoxLayout(inner)
            ilay.setContentsMargins(6, 6, 6, 6)
            ilay.setSpacing(3)

            for r in rows:
                line = QHBoxLayout(); line.setSpacing(6)
                txt = QLabel(f"<b>{r['key'].replace('_', ' ')}</b> "
                             f"<span style='color:{C.TEXT_MED}'>— {r['value']}</span>")
                txt.setWordWrap(True)
                txt.setFont(QFont("Courier New", 8))
                txt.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
                line.addWidget(txt, 1)

                meta = QLabel(f"{r['category'][:4]} · {r['updated'] or '—'}")
                meta.setFont(QFont("Courier New", 7))
                meta.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
                line.addWidget(meta)

                rm = QPushButton("✕")
                rm.setFixedSize(20, 20)
                rm.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
                rm.setCursor(Qt.CursorShape.PointingHandCursor)
                rm.setToolTip("Esquecer este item")
                rm.setStyleSheet(f"""
                    QPushButton {{ background: transparent; color: {C.TEXT_DIM};
                        border: 1px solid {C.BORDER}; border-radius: 3px; }}
                    QPushButton:hover {{ color: {C.RED}; border-color: {C.RED}; }}
                """)
                rm.clicked.connect(
                    lambda _=False, c=r["category"], k=r["key"]: self._forget(c, k))
                line.addWidget(rm)

                holder = QWidget()
                holder.setLayout(line)
                ilay.addWidget(holder)

            ilay.addStretch()
            scroll.setWidget(inner)
            self._lay.addWidget(scroll)

        close = QPushButton("FECHAR")
        close.setFixedHeight(30)
        close.setFont(QFont("Courier New", 9))
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 3px; }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        close.clicked.connect(self.hide)
        self._lay.addWidget(close)

        self._settle(before)
        # …and again once Qt has polished the new children, because the size
        # hint is not final until then. Harmless when the first pass already
        # got it right: _settle is idempotent.
        QTimer.singleShot(0, lambda g=before: self._settle(g))

    def _forget(self, category: str, key: str):
        from memory.memory_manager import forget
        forget(key, category)
        # Rebuild on the NEXT event-loop turn, not inside this click handler.
        # The rebuild destroys the very ✕ button that emitted this signal, and
        # Qt is entitled to touch the sender after a slot returns; tearing it
        # down mid-emission is how a widget ends up half-alive on screen.
        QTimer.singleShot(0, self._rebuild)


class _ScrollSafeCombo(QComboBox):
    """A dropdown that does not change when you scroll past it.

    Qt's default is that a combo box under the pointer swallows the wheel and
    steps its own value with it. Inside a scrolling panel that is not a
    convenience, it is a trap: scrolling down the list of settings silently
    changes whichever ones the pointer crossed on the way, and nothing on screen
    says so. It was reported as "selections move around when I scroll", and it
    is the same bug every Qt settings panel has until somebody fixes it.

    The wheel is only accepted when the box has been clicked into. Otherwise the
    event is passed up, which is what makes the panel scroll instead.
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        # StrongFocus so it can still be tabbed to and used from the keyboard;
        # the wheel is gated on having focus, not on being focusable.
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        if self.hasFocus():
            super().wheelEvent(e)
        else:
            e.ignore()




class ProvidersOverlay(_HudOverlay):
    """Choose what runs the assistant: Gemini Live, or your own stack.

    WHAT THE FIRST VERSION GOT WRONG, AND WHY IT IS WORTH WRITING DOWN
        It listed the PROVIDERS, and a provider here covers thirteen services at
        once because they all speak the same protocol. That is the right shape
        for the code — it is why `llm_openai.py` is one file instead of thirteen
        — and it is the wrong shape for a person.

        Watched in use: somebody who wanted to run a model on their own machine
        opened the dropdown, saw a single entry reading "OpenAI-compatible", and
        concluded the feature was not there. They were right to. Nobody looking
        for Ollama searches for the name of a protocol, and "OpenAI" is the last
        word you expect to find under "run it locally".

        So the panel now lists what people are actually looking for — Ollama, LM
        Studio, Groq, DeepSeek — from each provider's own `catalog`. One file
        behind the scenes, thirteen recognisable names in front of them.

    THE OTHER TWO CHANGES
        It was 560 pixels of stacked dropdowns with no grouping, which reads as
        a form to be endured rather than three decisions to be made. It is 760
        wide now, and the three parts of a conversation are three numbered boxes
        that say what they do in plain words.

        And every field a provider declares was shown at once — download folders,
        stability weights, thread counts. A setting almost nobody changes costs
        more in the confusion it adds to the five that matter than it saves for
        the one person who wants it, so `advanced` fields sit behind MORE.

    WHAT IT COSTS WHEN NOBODY OPENS IT
        Nothing. The button is built with the rest of the SETUP drawer, but the
        `providers` package is imported inside `__init__` of THIS class — on the
        click. Same lesson as the wake-word check that spent a measured 2.104
        seconds importing `openwakeword` on the Qt thread and made the drawer
        look broken.
    """

    changed = pyqtSignal()          # emitted on APPLY when the engine moved
    # Emitted from a worker thread when something the machine had to be asked
    # for — the installed voices — has arrived. A signal rather than a direct
    # call because the worker must not touch a widget.
    _live_ready = pyqtSignal()
    # (provider id, [(value, label), ...]) from a worker that went and asked an
    # endpoint what it offers.
    _models_ready = pyqtSignal(str, list)
    _OW = 760                       # the window's own minimum is 820

    # Which provider fills each slot, and what the slot is FOR — in the words
    # somebody configuring it would use, not the words the code uses.
    _SLOTS = (
        ("stt", "①", "HEARING",  "turns what you say into words"),
        ("llm", "②", "THINKING", "understands, decides, uses your tools"),
        ("tts", "③", "SPEAKING", "reads the answer out loud"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        # Imported HERE, on the click — never at startup. See the class docstring.
        from memory.config_manager import (get_pipeline, get_provider_config,
                                           get_provider_mode, get_sidecar_first,
                                           get_sidecar_provider)
        from providers import registry

        self._registry = registry
        self._get_cfg = get_provider_config
        # Warm anything a provider can only learn by asking the machine, off
        # this thread. The installed voice list costs a PowerShell subprocess —
        # measured at 1.70 seconds — and the form asks for it on every rebuild,
        # so without this the panel freezes for most of two seconds every time
        # a dropdown is touched. Started here rather than at startup, because
        # nothing in this folder may run before somebody opens it.
        self._live_ready.connect(self._on_live_ready)
        self._models_ready.connect(self._on_models_ready)
        self._model_cache: dict[str, list] = {}
        self._fetching: set = set()
        for _kind in ("tts", "stt", "llm"):
            for _decl in registry.discover(_kind):
                try:
                    _mod = __import__(f"providers.{_decl['_module']}",
                                      fromlist=["prefetch"])
                    _pf = getattr(_mod, "prefetch", None)
                    if _pf:
                        _pf(self._live_ready.emit)
                except Exception:
                    pass
        self._edits: dict[str, dict] = {}       # provider id -> {key: (widget, Field)}
        self._status: dict[str, QLabel] = {}    # provider id -> status line
        self._more: dict[str, bool] = {}        # provider id -> advanced shown
        # Fields deliberately not drawn — the catalog already answered them, or
        # they are behind MORE. Tracked rather than asked of Qt: see _fields_into.
        self._hidden: dict[str, set] = {}
        self._picked: dict[str, str] = {}       # slot -> catalog entry id

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            ProvidersOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 8px;
            }}
        """)
        self.setFixedWidth(self._OW)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 18)
        outer.setSpacing(10)

        title = QLabel("🔌  ENGINE  &  PROVIDERS")
        title.setFont(QFont("Courier New", 13, QFont.Weight.Bold))
        title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        outer.addWidget(title)

        sub = QLabel("Choose what powers the conversation. "
                     "Gemini is the default and needs nothing set up here.")
        sub.setWordWrap(True)
        sub.setFont(QFont("Courier New", 8))
        sub.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        outer.addWidget(sub)

        # ── Mode: two cards, not a dropdown ─────────────────────────────────
        # A dropdown hides the option you did not choose. This is the one
        # decision on the panel that changes everything below it, and both
        # answers deserve to be readable at the same time.
        self._mode = get_provider_mode()
        cards = QHBoxLayout(); cards.setSpacing(10)
        self._card_gemini = self._mode_card(
            "☁  GEMINI LIVE",
            "One connection carries your voice, its voice, the transcript and "
            "the tools together. The fastest option — about half a second to "
            "the first word.",
            "gemini")
        self._card_local = self._mode_card(
            "🖥  MY OWN SETUP",
            "Your choice of hearing, thinking and speaking. Can run entirely on "
            "this computer, with nothing leaving it. Slower: 1.5 to 4 seconds.",
            "pipeline")
        cards.addWidget(self._card_gemini)
        cards.addWidget(self._card_local)
        outer.addLayout(cards)

        # ── Body ────────────────────────────────────────────────────────────
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setStyleSheet(
            "QScrollArea { background: transparent; }"
            f"QScrollBar:vertical {{ background: {C.DARK}; width: 9px; "
            f"margin: 0; border-radius: 4px; }}"
            f"QScrollBar::handle:vertical {{ background: {C.BORDER_B}; "
            f"border-radius: 4px; min-height: 30px; }}"
            "QScrollBar::add-line, QScrollBar::sub-line { height: 0; }"
            "QScrollBar::add-page, QScrollBar::sub-page { background: none; }")
        self._scroll.setMinimumHeight(230)
        self._scroll.setMaximumHeight(360)
        outer.addWidget(self._scroll, 1)

        self._body = QWidget()
        self._body.setStyleSheet("background: transparent;")
        self._body_lay = QVBoxLayout(self._body)
        self._body_lay.setContentsMargins(0, 2, 8, 2)
        self._body_lay.setSpacing(10)
        self._scroll.setWidget(self._body)

        # Built BEFORE the body, because `_rebuild_body` writes into it — and
        # added to the layout after, so it still sits under the scroll area.
        self._footer = QLabel("")
        self._footer.setWordWrap(True)
        self._footer.setFont(QFont("Courier New", 7))
        self._footer.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")

        self._pipe = dict(get_pipeline())
        self._sidecar = get_sidecar_provider()
        self._sidecar_first = get_sidecar_first()
        self._rebuild_body()

        outer.addWidget(self._footer)

        row = QHBoxLayout(); row.setSpacing(8)
        apply_btn = QPushButton("▸  SAVE  &  APPLY")
        apply_btn.setFixedHeight(34)
        apply_btn.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        apply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        apply_btn.setStyleSheet(f"""
            QPushButton {{ background: {C.PRI_GHO}; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 4px; }}
            QPushButton:hover {{ background: {C.BORDER}; border-color: {C.PRI}; }}
        """)
        apply_btn.clicked.connect(self._apply)
        row.addWidget(apply_btn, 2)

        close = QPushButton("CLOSE")
        close.setFixedHeight(34)
        close.setFont(QFont("Courier New", 9))
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 4px; }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        close.clicked.connect(self.hide)
        row.addWidget(close, 1)
        outer.addLayout(row)
        self._refresh_cards()

    # ── pieces ───────────────────────────────────────────────────────────────
    def _mode_card(self, title: str, body: str, value: str) -> QPushButton:
        b = QPushButton()
        b.setCheckable(True)
        b.setMinimumHeight(84)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setText(f"{title}\n\n{body}")
        b.setFont(QFont("Courier New", 7))
        b.clicked.connect(lambda _=0, v=value: self._set_mode(v))
        b.setProperty("modeValue", value)
        return b

    def _refresh_cards(self) -> None:
        for card in (self._card_gemini, self._card_local):
            on = card.property("modeValue") == self._mode
            card.setChecked(on)
            card.setStyleSheet(f"""
                QPushButton {{
                    text-align: left; padding: 10px 12px;
                    background: {C.PRI_GHO if on else 'transparent'};
                    color: {C.TEXT if on else C.TEXT_DIM};
                    border: 1px solid {C.PRI_DIM if on else C.BORDER};
                    border-radius: 5px;
                }}
                QPushButton:hover {{ border-color: {C.BORDER_B}; }}
            """)

    def _on_live_ready(self) -> None:
        """A machine-supplied list has arrived — redraw once so it appears."""
        if not self.isHidden():
            self._rebuild_body()

    # ── Asking an endpoint what it has, without being asked to ──────────────
    def _fetch_models(self, pid: str) -> None:
        """Go and get the model list in the background.

        Pressing LIST worked, and making somebody press it was still wrong: at
        the moment a local server is chosen, the one thing they need is the list
        of models on it, and the app can simply go and read it. A button whose
        only job is "now do the obvious next thing" is a button that should not
        exist.

        Off the interface thread, because it is a network call — a local server
        answers in milliseconds and a cloud one does not, and a panel that
        freezes while it finds out is worse than one that fills in a second
        later. Failure is silent: not reaching the endpoint yet is the normal
        state while somebody is still typing an address, and TEST is where a
        real answer about reachability belongs."""
        import threading

        if not pid or pid in self._fetching:
            return
        try:
            values = self._values(pid) or dict(self._get_cfg(pid))
        except Exception:
            values = dict(self._get_cfg(pid))
        if not values.get("base_url") and not values.get("api_key"):
            return
        self._fetching.add(pid)

        def work():
            items = []
            try:
                inst = self._registry.build(pid, values)
                if hasattr(inst, "models"):
                    items = [(m, m) for m in inst.models(timeout=6.0)]
                elif hasattr(inst, "voices"):
                    items = list(inst.voices())
            except Exception:
                items = []
            finally:
                self._fetching.discard(pid)
            if items:
                self._models_ready.emit(pid, items)

        threading.Thread(target=work, daemon=True).start()

    def _prepare(self, pid: str) -> None:
        """Let a provider get itself ready as soon as it is configured.

        Piper uses it to download the chosen voice. Generic on purpose: the
        panel asks whether the module has a `prepare`, and providers that do not
        need one are simply skipped — nothing here knows what a voice is."""
        import threading

        try:
            decl = self._registry.get_declaration(pid)
            mod = __import__(f"providers.{decl['_module']}", fromlist=["prepare"])
            fn = getattr(mod, "prepare", None)
        except Exception:
            fn = None
        if fn is None:
            return
        values = self._values(pid) or dict(self._get_cfg(pid))

        def report(ok, msg):
            colour = C.TEXT_DIM if ok is None else (C.GREEN if ok else C.RED)
            mark = "" if ok is None else ("✓  " if ok else "✕  ")
            QTimer.singleShot(0, lambda: self._say(pid, mark + msg, colour))

        threading.Thread(target=lambda: fn(values, report), daemon=True).start()

    def _on_models_ready(self, pid: str, items: list) -> None:
        self._model_cache[pid] = list(items)
        if self.isHidden():
            return
        key = "voice_id" if any(v != l for v, l in items) else "model"
        entry = self._edits.get(pid, {}).get(key)
        if entry is None:
            entry = self._edits.get(pid, {}).get("model")
        if entry is None or not isinstance(entry[0], QComboBox):
            return
        box = entry[0]
        keep = box.currentText()
        box.clear()
        for value, label in items:
            box.addItem(str(label), str(value))
        j = box.findData(keep)
        if j >= 0:
            box.setCurrentIndex(j)
        elif keep:
            box.setCurrentText(keep)
        self._say(pid, f"{len(items)} model{'s' if len(items) != 1 else ''} "
                       f"found on this server — pick one above.", C.TEXT_DIM)

    def _set_mode(self, value: str) -> None:
        if value == self._mode:
            self._refresh_cards()
            return
        self._mode = value
        self._remember_edits()
        self._refresh_cards()
        QTimer.singleShot(0, self._rebuild_body)

    def _box(self, title_widgets: list) -> tuple[QWidget, QVBoxLayout]:
        """A bordered section. Grouping is the difference between three
        decisions and eleven controls."""
        w = QWidget()
        w.setStyleSheet(f"background: {C.PANEL}; border: 1px solid {C.BORDER}; "
                        f"border-radius: 5px;")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 11)
        lay.setSpacing(5)
        for tw in title_widgets:
            lay.addWidget(tw)
        return w, lay

    def _label(self, text: str, size: int = 8, colour: str = None,
               bold: bool = False) -> QLabel:
        lb = QLabel(text)
        lb.setWordWrap(True)
        lb.setFont(QFont("Courier New", size,
                         QFont.Weight.Bold if bold else QFont.Weight.Normal))
        lb.setStyleSheet(f"color: {colour or C.TEXT_MED}; background: transparent; "
                         f"border: none;")
        return lb

    def _combo(self) -> QComboBox:
        box = _ScrollSafeCombo()
        box.setFont(QFont("Courier New", 8))
        box.setFixedHeight(29)
        box.setStyleSheet(
            f"QComboBox {{ background: {C.DARK}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 3px 9px; }}"
            f"QComboBox:hover {{ border-color: {C.BORDER_B}; }}"
            f"QComboBox::drop-down {{ border: none; width: 18px; }}"
            f"QComboBox QAbstractItemView {{ background: {C.DARK}; color: {C.TEXT}; "
            f"selection-background-color: {C.PRI_GHO}; "
            f"border: 1px solid {C.BORDER_B}; padding: 2px; }}")
        return box

    def _line(self, text: str = "") -> QLineEdit:
        w = QLineEdit(text)
        w.setFont(QFont("Courier New", 8))
        w.setFixedHeight(27)
        w.setStyleSheet(
            f"QLineEdit {{ background: {C.DARK}; color: {C.TEXT}; "
            f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 2px 9px; }}"
            f"QLineEdit:focus {{ border-color: {C.PRI_DIM}; }}")
        return w

    def _btn(self, text: str, slot, colour: str = None) -> QPushButton:
        b = QPushButton(text)
        b.setFixedHeight(25)
        b.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        col = colour or C.TEXT_MED
        b.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {col};
                border: 1px solid {C.BORDER}; border-radius: 3px; padding: 0 12px; }}
            QPushButton:hover {{ border-color: {C.BORDER_B}; color: {C.TEXT}; }}
        """)
        b.clicked.connect(slot)
        return b

    # ── catalog ──────────────────────────────────────────────────────────────
    def _catalog(self, kind: str) -> list[tuple[str, str, dict, dict]]:
        """(provider id, entry id, entry, declaration) for one slot.

        A provider with no catalog contributes itself as a single entry, so
        nothing has to declare one to appear."""
        out = []
        for decl in self._registry.discover(kind):
            entries = decl.get("catalog") or (
                {"id": decl["id"], "label": decl["label"],
                 "note": decl.get("hint", ""), "local": None, "values": {}},)
            for e in entries:
                out.append((decl["id"], e["id"], e, decl))
        return out

    def _current_entry(self, kind: str, pid: str) -> str:
        """Which catalog entry is selected.

        STORED, not derived. The first version worked it out by comparing the
        saved address against each entry's — which is elegant and wrong, and it
        showed up immediately: pick "Whisper on this computer", reopen the
        panel, and the box reads "— not set —" while the form beneath it is
        fully drawn. That entry's address is the empty string, so any config
        whose address had ever been touched matched nothing and fell through to
        no selection at all.

        The entry is a CHOICE somebody made, not a fact about the settings.
        Choices get stored. The derivation is kept only as a fallback for a
        config written before this key existed."""
        if not pid:
            return ""
        cfg = self._get_cfg(pid)
        saved = str(cfg.get("catalog") or "").strip()
        entries = [(eid, entry) for _p, eid, entry, _d in self._catalog(kind)
                   if _p == pid]
        if saved and any(eid == saved for eid, _e in entries):
            return saved

        # Written before the key existed: work it out once, from the address.
        best = ""
        for eid, entry in entries:
            vals = entry.get("values") or {}
            if not vals:
                best = best or eid            # a catch-all like "Something else"
                continue
            if all(str(cfg.get(k, "")).rstrip("/") == str(v).rstrip("/")
                   for k, v in vals.items() if k in ("base_url", "backend")):
                return eid
        return best or (entries[0][0] if len(entries) == 1 else "")

    # ── body ─────────────────────────────────────────────────────────────────
    def _clear(self, lay) -> None:
        while lay.count():
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                self._clear(item.layout())

    def _rebuild_body(self) -> None:
        # Keep whatever is in the boxes before they are destroyed.
        #
        # A redraw can be triggered by things the person did not do: a model
        # list arriving from a background fetch, a slot changing, the panel
        # settling after a click. Every one of those replaces the widgets, and
        # anything typed but not yet saved went with them — most visibly a model
        # name entered by hand, which came back empty on SAVE with no
        # indication that it had been dropped.
        self._remember_edits()
        self._clear(self._body_lay)
        self._edits.clear()
        self._status.clear()

        if self._mode == "pipeline":
            for slot, num, name, what in self._SLOTS:
                self._body_lay.addWidget(self._slot_box(slot, num, name, what))
        else:
            w, lay = self._box([])
            lay.addWidget(self._label(
                "Nothing to set up. Your voice goes to Gemini and comes back as "
                "speech over one connection, with the transcript and every tool "
                "call on the same wire.", 8, C.TEXT_DIM))
            lay.addWidget(self._label(
                "Pick MY OWN SETUP above to run it on your own machine, or "
                "through another company's model.", 7, C.TEXT_DIM))
            self._body_lay.addWidget(w)

        self._body_lay.addWidget(self._sidecar_box_widget())
        self._body_lay.addStretch(1)
        self._update_footer()

    def _slot_box(self, slot: str, num: str, name: str, what: str) -> QWidget:
        head = self._label(f"{num}  {name}", 9, C.PRI, bold=True)
        w, lay = self._box([head, self._label(what, 7, C.TEXT_DIM)])

        entries = self._catalog(slot)
        box = self._combo()
        box.addItem("— not set —", ("", ""))
        for pid, eid, entry, decl in entries:
            label = entry["label"]
            if entry.get("local") is True:
                label = f"🖥  {label}"
            elif entry.get("local") is False:
                label = f"☁  {label}"
            else:
                label = f"    {label}"
            note = entry.get("note") or ""
            if not decl.get("_available", True):
                note = (note + " · needs install").strip(" ·")
            box.addItem(f"{label}{'   —  ' + note if note else ''}", (pid, eid))

        pid_now = self._pipe.get(slot, "")
        eid_now = self._picked.get(slot) or self._current_entry(slot, pid_now)
        idx = box.findData((pid_now, eid_now)) if pid_now else 0
        if pid_now and idx < 0:
            # A provider IS chosen — the form for it is drawn right below — so
            # the box must never read "not set". It did, and it was the first
            # thing anybody noticed: an entry whose settings no longer match
            # any catalog row (upgraded from an older layout, or edited by
            # hand) resolved to nothing at all, and the panel contradicted
            # itself on screen. Falling back to that provider's first row is
            # always closer to the truth than claiming nothing is selected.
            for i in range(box.count()):
                data = box.itemData(i)
                if data and data[0] == pid_now:
                    idx = i
                    self._picked[slot] = data[1]
                    break
        box.setCurrentIndex(idx if idx >= 0 else 0)
        box.currentIndexChanged.connect(
            lambda _i, s=slot, b=box: self._slot_changed(s, b))
        if pid_now:
            QTimer.singleShot(0, lambda p=pid_now: self._prepare(p))
        lay.addWidget(box)

        if pid_now:
            self._fields_into(lay, slot, pid_now, eid_now)
            # If a list was already fetched, use it; if not, go and get one.
            if self._model_cache.get(pid_now):
                QTimer.singleShot(0, lambda p=pid_now: self._on_models_ready(
                    p, self._model_cache[p]))
            else:
                QTimer.singleShot(0, lambda p=pid_now: self._fetch_models(p))
        return w

    def _slot_changed(self, slot: str, box: QComboBox) -> None:
        pid, eid = box.currentData() or ("", "")
        self._remember_edits()
        self._pipe[slot] = pid
        self._picked[slot] = eid
        if pid and eid:
            # Applying the shortcut is the entire point of the catalog: pick
            # Ollama and the address is already right. The choice itself is
            # saved alongside it — see _current_entry for why.
            from memory.config_manager import save_provider_config
            for _p, _e, entry, _d in self._catalog(slot):
                if _p == pid and _e == eid:
                    values = dict(entry.get("values") or {})
                    values["catalog"] = eid
                    save_provider_config(pid, values)
                    break
            self._fetch_models(pid)
        QTimer.singleShot(0, self._rebuild_body)

    def _fields_into(self, lay, slot: str, pid: str, eid: str) -> None:
        from providers.base import Field

        decl = self._registry.get_declaration(pid)
        if decl is None:
            return
        stored = dict(self._get_cfg(pid))
        entry = next((e for p, i, e, _ in self._catalog(slot)
                      if p == pid and i == eid), {})
        is_local = entry.get("local") is True
        entry_values = entry.get("values") or {}
        # An entry that MENTIONS the address has answered it — including
        # answering it with "", which is what the local speech recogniser does
        # because it does not use one at all. Testing the value rather than the
        # presence of the key is what put an empty "API address" box under
        # "Whisper on this computer", inviting somebody to fill in a field that
        # backend never reads.
        custom = "base_url" not in entry_values

        # Three buckets, tracked explicitly.
        #
        # `isHidden()` is NOT a usable test for "I hid this on purpose": a widget
        # that has not been added to a layout yet is already hidden, so asking it
        # returned True for every field and the form came up completely empty.
        # Which of these a field lands in is a decision made here, so it is kept
        # here rather than inferred from Qt afterwards.
        shown: dict = {}        # drawn now
        carried: dict = {}      # kept for saving, never drawn — answered by the catalog
        advanced: list = []     # drawn only behind MORE

        for f in decl.get("needs", ()):
            if not isinstance(f, Field):
                continue
            # Do not show what the catalog entry already answered. The address
            # somebody did not have to type is one more thing to read and one
            # more thing to break; a key a local server never asks for is a box
            # that makes people think they need an account.
            if f.key == "base_url" and not custom:
                carried[f.key] = (self._line(
                    str(stored.get(f.key, f.default) or "")), f)
                continue
            if f.key == "api_key" and is_local:
                carried[f.key] = (self._line(str(stored.get(f.key, "") or "")), f)
                continue
            if f.key == "backend":
                carried[f.key] = (self._line(
                    str(entry.get("values", {}).get("backend")
                        or stored.get(f.key, f.default) or "")), f)
                continue
            w = self._make_widget(pid, f, stored.get(f.key, f.default))
            if f.advanced:
                advanced.append((f, w))
            else:
                shown[f.key] = (w, f)

        for _key, (w, f) in shown.items():
            lay.addWidget(self._label(
                f.label + ("" if f.required else "   (optional)"), 7, C.TEXT_DIM))
            lay.addWidget(w)
            # A text box already shows its hint as placeholder text. Adding the
            # label as well printed every hint twice, which is how the panel
            # came to look careless.
            if f.hint and not isinstance(w, QLineEdit):
                lay.addWidget(self._label(f.hint, 7, C.TEXT_DIM))

        fields = dict(shown)
        fields.update(carried)
        self._hidden[pid] = set(carried) | {f.key for f, _w in advanced}

        # Buttons and status.
        status = self._label("", 7, C.TEXT_DIM)
        self._status[pid] = status

        brow = QHBoxLayout(); brow.setSpacing(6)
        brow.addWidget(self._btn("TEST", lambda _=0, p=pid: self._test(p), C.PRI))
        # Not "LIST" any more: the list arrives on its own when a service is
        # chosen. This is the button for when it did not — the server was
        # starting up, or a model has just been pulled.
        if any(k in shown for k in ("model", "voice_id", "voice")):
            brow.addWidget(self._btn("↻ REFRESH", lambda _=0, p=pid: self._list(p)))
        if advanced:
            brow.addWidget(self._btn(
                ("⌃ LESS" if self._more.get(pid) else "⌄ MORE"),
                lambda _=0, p=pid: self._toggle_more(p)))
        if not decl.get("_available", True) and decl.get("install"):
            brow.addWidget(self._btn(f"INSTALL {decl['install']}",
                                     lambda _=0, p=pid: self._install(p), C.ACC2))
        brow.addStretch(1)
        holder = QWidget()
        holder.setStyleSheet("background: transparent; border: none;")
        holder.setLayout(brow)
        lay.addWidget(holder)
        lay.addWidget(status)

        if self._more.get(pid):
            lay.addWidget(self._label("─" * 46, 7, C.BORDER))
            for f, w in advanced:
                lay.addWidget(self._label(f"{f.label}   (optional)", 7, C.TEXT_DIM))
                lay.addWidget(w)
                if f.hint and not isinstance(w, QLineEdit):
                    lay.addWidget(self._label(f.hint, 7, C.TEXT_DIM))
                fields[f.key] = (w, f)
                self._hidden[pid].discard(f.key)
        else:
            for f, w in advanced:
                fields[f.key] = (w, f)

        self._edits[pid] = fields

    def _make_widget(self, pid: str, f, value):
        if f.kind == "choice":
            w = self._combo()
            choices = list(self._live_choices(pid, f.key) or f.choices)
            if not f.required:
                w.addItem("— default —", "")
            for c in choices:
                w.addItem(str(c), str(c))
            w.setEditable(f.key in ("base_url", "model", "voice_id"))
            if w.isEditable():
                w.lineEdit().setStyleSheet(f"color: {C.TEXT}; background: transparent;")
            if value:
                j = w.findData(str(value))
                if j < 0:
                    w.addItem(str(value), str(value))
                    j = w.count() - 1
                w.setCurrentIndex(j)
                if w.isEditable():
                    w.setCurrentText(str(value))
            return w
        if f.kind == "bool":
            w = self._combo()
            w.addItem("no", "")
            w.addItem("yes", "1")
            w.setCurrentIndex(1 if str(value) in ("1", "True", "true") else 0)
            return w
        w = self._line(str(value if value is not None else ""))
        if f.kind == "secret":
            w.setEchoMode(QLineEdit.EchoMode.Password)
        if f.hint:
            w.setPlaceholderText(f.hint[:64])
        return w

    def _toggle_more(self, pid: str) -> None:
        self._more[pid] = not self._more.get(pid)
        self._remember_edits()
        QTimer.singleShot(0, self._rebuild_body)

    def _sidecar_box_widget(self) -> QWidget:
        head = self._label("⚡  BACKGROUND REQUESTS", 9, C.PRI, bold=True)
        w, lay = self._box([head])
        lay.addWidget(self._label(
            "Reading a document, looking at your screen, writing code — the "
            "assistant's own requests, not the conversation. These use Gemini's "
            "text quota, which runs out before the voice does. Sending them "
            "somewhere else keeps them working, and changes nothing you hear.",
            7, C.TEXT_DIM))

        # Read the stored choice BEFORE the box exists. The first version asked
        # `_sidecar_choice()`, which reads the combo — and at this point that is
        # the empty box being built, so the answer was always "nothing chosen"
        # and the form under it never appeared.
        cur_pid = self._sidecar
        cur_eid = self._current_entry("llm", cur_pid) if cur_pid else ""

        self._sidecar_combo = self._combo()
        self._sidecar_combo.addItem("Gemini only  —  the way it has always been",
                                    ("", ""))
        for pid, eid, entry, decl in self._catalog("llm"):
            mark = "🖥" if entry.get("local") else ("☁" if entry.get("local")
                                                   is False else "  ")
            self._sidecar_combo.addItem(
                f"{mark}  Fall back to {entry['label']}", (pid, eid))
        i = self._sidecar_combo.findData((cur_pid, cur_eid)) if cur_pid else 0
        if cur_pid and i < 0:
            for j in range(1, self._sidecar_combo.count()):
                if (self._sidecar_combo.itemData(j) or ("", ""))[0] == cur_pid:
                    i = j
                    break
        self._sidecar_combo.setCurrentIndex(max(0, i))
        self._sidecar_combo.currentIndexChanged.connect(self._sidecar_changed)
        lay.addWidget(self._sidecar_combo)

        self._first_combo = self._combo()
        self._first_combo.addItem("Try Gemini first  —  faster", "after")
        self._first_combo.addItem(
            "Try the other one first  —  keeps more on your machine", "before")
        self._first_combo.setCurrentIndex(1 if self._sidecar_first else 0)
        lay.addWidget(self._first_combo)

        # In pipeline mode the model chosen for ② THINKING answers these too, so
        # there is nothing more to fill in. In Gemini mode there IS no ② section
        # — and the first version still said "it uses whatever you set up under
        # ② THINKING", which named a box that was not on the screen. So a
        # service picked here gets its own form, right here.
        if cur_pid:
            if self._mode == "pipeline" and cur_pid == self._pipe.get("llm"):
                lay.addWidget(self._label(
                    "Uses the model you chose for ② THINKING.", 7, C.TEXT_DIM))
            else:
                self._fields_into(lay, "llm", cur_pid, cur_eid)
        else:
            lay.addWidget(self._label(
                "Left as it is, these keep using Gemini and stop working when "
                "its text quota runs out.", 7, C.TEXT_DIM))
        return w

    def _sidecar_choice(self) -> tuple:
        """(provider id, catalog entry id) for the background-request model."""
        box = getattr(self, "_sidecar_combo", None)
        if box is not None:
            data = box.currentData()
            if isinstance(data, tuple):
                return data
        pid = self._sidecar
        return (pid, self._current_entry("llm", pid) if pid else "")

    def _sidecar_changed(self, _ix) -> None:
        pid, eid = self._sidecar_choice()
        self._remember_edits()
        self._sidecar = pid
        if pid and eid:
            from memory.config_manager import save_provider_config
            for _p, _e, entry, _d in self._catalog("llm"):
                if _p == pid and _e == eid:
                    values = dict(entry.get("values") or {})
                    values["catalog"] = eid
                    save_provider_config(pid, values)
                    break
        QTimer.singleShot(0, self._rebuild_body)

    def _update_footer(self) -> None:
        if self._mode != "pipeline":
            self._footer.setText(
                "Gemini Live. Nothing on this panel changes the conversation.")
            return
        missing = [name for slot, _n, name, _w in self._SLOTS
                   if not self._pipe.get(slot)]
        if "THINKING" in missing:
            self._footer.setText(
                "⚠  ② THINKING is not set — without it the assistant falls back "
                "to Gemini Live and says so in the log.")
        elif missing:
            words = " and ".join(f"{m.lower()}" for m in missing)
            self._footer.setText(
                f"Only {words} is missing — it will run, but you will type "
                f"instead of speak, or read instead of listen.")
        else:
            self._footer.setText(
                "All three set. SAVE & APPLY reconnects; the conversation is kept.")

    # ── actions ──────────────────────────────────────────────────────────────
    def _live_choices(self, pid: str, key: str) -> tuple:
        try:
            decl = self._registry.get_declaration(pid)
            mod = __import__(f"providers.{decl['_module']}", fromlist=["choices_for"])
            fn = getattr(mod, "choices_for", None)
            return tuple(fn(key)) if fn else ()
        except Exception:
            return ()

    def _values(self, pid: str) -> dict:
        out = {}
        hidden = self._hidden.get(pid, set())
        stored = self._get_cfg(pid)
        for key, (w, _f) in self._edits.get(pid, {}).items():
            if isinstance(w, QComboBox):
                value = (w.currentText().strip() if w.isEditable()
                         else (w.currentData() or ""))
            else:
                value = w.text().strip()
            # A field nobody can see must never blank out a setting that has
            # one. These widgets are rebuilt on every redraw, and a redraw that
            # raced a background fetch could recreate a hidden address as empty
            # and then save that over a working one — leaving a pipeline that
            # had been configured correctly pointing at nothing, with no visible
            # cause. Clearing a value is still possible; it just has to be done
            # in a box that is on screen.
            if not value and key in hidden and stored.get(key):
                continue
            out[key] = value
        return out

    def _remember_edits(self) -> None:
        """Keep what has been typed when the form is rebuilt.

        Without it, changing the speech engine wiped an API key somebody had
        just entered into the box above."""
        from memory.config_manager import save_provider_config
        for pid in list(self._edits):
            try:
                save_provider_config(pid, self._values(pid))
            except Exception:
                pass

    def _say(self, pid: str, text: str, colour: str) -> None:
        lb = self._status.get(pid)
        if lb is not None:
            lb.setText(text)
            lb.setStyleSheet(f"color: {colour}; background: transparent; border: none;")

    def _test(self, pid: str) -> None:
        # Read the boxes BEFORE letting Qt run. `processEvents` will happily
        # deliver a queued rebuild, which deletes the very widgets this is
        # about to read — and a deleted QWidget raises rather than returning
        # something wrong, so it takes the click down with it.
        values = self._values(pid)
        self._say(pid, "checking…", C.TEXT_DIM)
        QApplication.processEvents()
        try:
            inst = self._registry.build(pid, values)
            probe = getattr(inst, "probe", None)
            if probe is None:
                self._say(pid, "Nothing to check for this one.", C.TEXT_DIM)
                return
            ok, msg = probe()
        except Exception as e:
            self._say(pid, f"✕  {type(e).__name__}: {str(e)[:150]}", C.RED)
            return
        self._say(pid, ("✓  " if ok else "✕  ") + msg, C.GREEN if ok else C.ACC)
        # TEST is also where "can this model see?" gets answered — by asking the
        # endpoint, not the user. Write the answer back into the stored settings
        # so the assistant is told the truth about its own eyes.
        seen = (getattr(inst, "caps", {}) or {}).get("vision")
        if ok and seen is not None:
            from memory.config_manager import save_provider_config
            save_provider_config(pid, {"vision": "1" if seen else ""})
            entry = self._edits.get(pid, {}).get("vision")
            if entry is not None and isinstance(entry[0], QComboBox):
                entry[0].setCurrentIndex(1 if seen else 0)

    def _list(self, pid: str) -> None:
        values = self._values(pid)          # before processEvents — see _test
        self._say(pid, "reading…", C.TEXT_DIM)
        QApplication.processEvents()
        try:
            inst = self._registry.build(pid, values)
            if hasattr(inst, "models"):
                items, key = [(m, m) for m in inst.models()], "model"
            elif hasattr(inst, "voices"):
                items, key = list(inst.voices()), "voice_id"
            else:
                self._say(pid, "Nothing to list for this one.", C.TEXT_DIM)
                return
        except Exception as e:
            self._say(pid, f"✕  {type(e).__name__}: {str(e)[:150]}", C.RED)
            return

        entry = self._edits.get(pid, {}).get(key)
        if entry is None or not items:
            self._say(pid, f"✓  {len(items)} found." if items else "None found.",
                      C.GREEN if items else C.TEXT_DIM)
            return
        box = entry[0]
        if isinstance(box, QComboBox):
            keep = box.currentText()
            box.clear()
            for value, label in items:
                box.addItem(str(label), str(value))
            j = box.findData(keep)
            box.setCurrentIndex(j if j >= 0 else 0)
        else:
            self._say(pid, f"✓  {len(items)} available: "
                           f"{', '.join(str(v) for v, _ in items[:8])}", C.GREEN)
            return
        self._say(pid, f"✓  {len(items)} available — pick one above.", C.GREEN)

    def _install(self, pid: str) -> None:
        """Fetch a provider's optional dependency, off the Qt thread — pip takes
        tens of seconds and a frozen window looks like a crashed one."""
        import subprocess
        import sys as _sys
        import threading

        decl = self._registry.get_declaration(pid) or {}
        pkg = decl.get("install")
        if not pkg:
            return
        self._say(pid, f"installing {pkg} — this can take a minute…", C.ACC2)

        def work():
            try:
                r = subprocess.run(
                    [_sys.executable, "-m", "pip", "install", pkg],
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900)
                good = r.returncode == 0
                tail = r.stdout.decode("utf-8", "replace").strip().splitlines()
                msg = ("✓  installed — close and reopen this panel"
                       if good else (tail[-1][:150] if tail else "pip failed"))
            except Exception as e:
                good, msg = False, f"{type(e).__name__}: {str(e)[:120]}"
            QTimer.singleShot(0, lambda: self._say(pid, msg,
                                                   C.GREEN if good else C.RED))

        threading.Thread(target=work, daemon=True).start()

    def _apply(self) -> None:
        from memory.config_manager import (get_pipeline, get_provider_mode,
                                           save_providers)

        before = (get_provider_mode(), dict(get_pipeline()))

        # ONE write, not five. See save_providers for what the five cost.
        creds = {pid: self._values(pid) for pid in list(self._edits)}
        for slot, eid in self._picked.items():
            pid = self._pipe.get(slot, "")
            if pid and eid:
                creds.setdefault(pid, {})["catalog"] = eid
        sidecar_pid, sidecar_eid = self._sidecar_choice()
        if sidecar_pid and sidecar_eid:
            creds.setdefault(sidecar_pid, {}).setdefault("catalog", sidecar_eid)

        save_providers(
            mode=self._mode,
            pipeline={"stt": self._pipe.get("stt", ""),
                      "llm": self._pipe.get("llm", ""),
                      "tts": self._pipe.get("tts", "")},
            creds=creds,
            sidecar=sidecar_pid,
            sidecar_first=self._first_combo.currentData() == "before",
        )

        # Providers are cached by configuration; a changed setting must not go
        # on being served by an object built from the old one.
        try:
            self._registry.reset()
        except Exception:
            pass

        after = (get_provider_mode(), dict(get_pipeline()))
        self.hide()
        # Background-request settings take effect on the next call with no
        # reconnect. Only the conversation engine needs the session rebuilt.
        if before != after:
            self.changed.emit()




class ClipboardPanel(QWidget):
    """Floating panel shown when text is copied — offers quick Jarvis actions."""

    action_requested = pyqtSignal(str)
    _W, _H = 326, 112

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            ClipboardPanel {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        self.setFixedWidth(self._W)
        self._clip_text = ""

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 7)
        lay.setSpacing(4)

        hdr = QHBoxLayout(); hdr.setSpacing(4)
        icon_lbl = QLabel("◈  TEXTO COPIADO DETECTADO")
        icon_lbl.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        icon_lbl.setStyleSheet(f"color: {C.ACC2}; background: transparent;")
        hdr.addWidget(icon_lbl); hdr.addStretch()
        x_btn = QPushButton("✕")
        x_btn.setFixedSize(16, 16)
        x_btn.setFont(QFont("Courier New", 8))
        x_btn.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent; border: none;")
        x_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        x_btn.clicked.connect(self.hide)
        hdr.addWidget(x_btn)
        lay.addLayout(hdr)

        self._preview = QLabel()
        self._preview.setFont(QFont("Courier New", 8))
        self._preview.setStyleSheet(f"""
            color: {C.TEXT}; background: {C.PANEL2};
            border: 1px solid {C.BORDER}; border-radius: 3px; padding: 4px 6px;
        """)
        self._preview.setWordWrap(False)
        self._preview.setFixedHeight(28)
        lay.addWidget(self._preview)

        btn_row = QHBoxLayout(); btn_row.setSpacing(4)
        _bs = (f"QPushButton {{ background: {C.PANEL2}; color: {C.TEXT_MED}; "
               f"border: 1px solid {C.BORDER}; border-radius: 2px; }}"
               f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.BORDER_B}; }}")
        for label, cmd_fmt in [
            ("TRANSLATE", "Translate this text to English: {text}"),
            ("SUMMARISE", "Summarise this: {text}"),
            ("EXPLAIN",   "Explain this: {text}"),
            ("FIX",       "Fix grammar and spelling: {text}"),
        ]:
            b = QPushButton(label)
            b.setFixedHeight(22)
            b.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(_bs)
            b.clicked.connect(lambda _, c=cmd_fmt: self._trigger(c))
            btn_row.addWidget(b)
        lay.addLayout(btn_row)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self.hide)
        self.hide()

    def _trigger(self, cmd_fmt: str):
        if self._clip_text:
            self.action_requested.emit(cmd_fmt.format(text=self._clip_text[:800]))
        self.hide()

    def show_clipboard(self, text: str):
        self._clip_text = text
        preview = text[:58].replace('\n', ' ')
        if len(text) > 58:
            preview += "…"
        self._preview.setText(f'"{preview}"')
        self.show(); self.raise_()
        self._dismiss_timer.start(8000)


class PluginSettingsOverlay(QWidget):
    """Floating overlay — renders per-plugin settings forms.

    Fully generic: it iterates the settings schemas a plugin declared via its
    PLUGIN_SETTINGS constant (delivered by PluginRegistry.settings_schemas) and
    builds a form for each. It knows NOTHING about any specific plugin, so the
    core stays clean and plugins remain pure drop-in — install a plugin that
    declares fields (e.g. the 3D-printer suite) and its section appears here;
    install none and this panel simply says there's nothing to configure.
    """

    _test_done = pyqtSignal(str, bool, str)   # namespace, ok, message
    _OW = 460

    def __init__(self, sections: list[dict], parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            PluginSettingsOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 6px;
            }}
        """)
        self._sections = sections or []
        self._widgets: dict[tuple, object] = {}    # (namespace, key) -> input widget
        self._types:   dict[tuple, str]    = {}     # (namespace, key) -> field type
        self._status_labels: dict[str, QLabel] = {} # namespace -> status QLabel
        self._test_done.connect(self._on_test_done)

        self._fs = (f"QLineEdit {{ background: {C.DARK}; color: {C.TEXT}; "
                    f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 4px 8px; }}"
                    f"QLineEdit:focus {{ border: 1px solid {C.PRI}; }}")

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 16)
        root.setSpacing(8)

        root.addWidget(self._lbl("⚙  CONFIGURAÇÕES DE PLUGINS", 12, True))
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        root.addWidget(sep)

        if not self._sections:
            root.addWidget(self._lbl(
                "Nenhum plugin com configurações está instalado.\nDrop a plugin that needs "
                "settings (like the 3D-printer suite) into the plugins folder and "
                "it will show up here.", 9, color=C.TEXT_DIM))
        else:
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setFrameShape(QFrame.Shape.NoFrame)
            scroll.setStyleSheet("QScrollArea { background: transparent; }")
            inner = QWidget()
            inner.setStyleSheet("background: transparent;")
            form = QVBoxLayout(inner)
            form.setContentsMargins(0, 0, 6, 0)
            form.setSpacing(6)
            for sec in self._sections:
                self._build_section(form, sec)
            form.addStretch(1)
            scroll.setWidget(inner)
            root.addWidget(scroll, 1)

        # ── bottom buttons ───────────────────────────────────────────────────
        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        if self._sections:
            save_btn = QPushButton("▸  SALVAR")
            save_btn.setFixedHeight(34)
            save_btn.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
            save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            save_btn.setStyleSheet(f"""
                QPushButton {{ background: transparent; color: {C.PRI};
                    border: 1px solid {C.PRI_DIM}; border-radius: 3px; }}
                QPushButton:hover {{ background: {C.PRI_GHO}; border: 1px solid {C.PRI}; }}
            """)
            save_btn.clicked.connect(self._save_all)
            btn_row.addWidget(save_btn)

        close_btn = QPushButton("FECHAR")
        close_btn.setFixedHeight(34)
        close_btn.setFont(QFont("Courier New", 9))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{ background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 3px; }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        close_btn.clicked.connect(self.hide)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

    # ── helpers ───────────────────────────────────────────────────────────────
    def _lbl(self, txt, fs=9, bold=False, color=C.PRI,
             align=Qt.AlignmentFlag.AlignLeft):
        w = QLabel(txt); w.setAlignment(align); w.setWordWrap(True)
        w.setFont(QFont("Courier New", fs,
                        QFont.Weight.Bold if bold else QFont.Weight.Normal))
        w.setStyleSheet(f"color: {color}; background: transparent;")
        return w

    def _build_section(self, form: QVBoxLayout, sec: dict):
        ns     = sec.get("namespace") or sec.get("plugin") or "plugin"
        title  = sec.get("title") or ns
        fields = sec.get("fields") or []
        values = sec.get("values") or {}

        form.addSpacing(4)
        form.addWidget(self._lbl(title, 10, True, C.PRI))

        for field in fields:
            if not isinstance(field, dict) or not field.get("key"):
                continue
            key   = field["key"]
            ftype = (field.get("type") or "text").lower()
            label = field.get("label") or key
            default = field.get("default")
            stored  = values.get(key, default)

            form.addWidget(self._lbl(label.upper(), 8, color=C.TEXT_DIM))

            if ftype == "choice":
                w = QComboBox()
                w.addItems([str(o) for o in field.get("options", [])])
                w.setFont(QFont("Courier New", 9))
                w.setFixedHeight(30)
                w.setStyleSheet(
                    f"QComboBox {{ background: {C.DARK}; color: {C.TEXT}; "
                    f"border: 1px solid {C.BORDER}; border-radius: 3px; padding: 2px 8px; }}"
                    f"QComboBox QAbstractItemView {{ background: {C.DARK}; color: {C.TEXT}; "
                    f"selection-background-color: {C.PRI_GHO}; }}")
                if stored is not None:
                    w.setCurrentText(str(stored))
            elif ftype == "toggle":
                w = QPushButton()
                w.setCheckable(True)
                w.setChecked(bool(stored))
                w.setFixedHeight(28)
                w.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
                w.setCursor(Qt.CursorShape.PointingHandCursor)
                self._style_toggle(w)
                w.toggled.connect(lambda _=False, b=w: self._style_toggle(b))
            else:  # text / password
                w = QLineEdit("" if stored is None else str(stored))
                w.setFont(QFont("Courier New", 10))
                w.setFixedHeight(30)
                w.setStyleSheet(self._fs)
                if field.get("placeholder"):
                    w.setPlaceholderText(str(field["placeholder"]))
                if ftype == "password":
                    w.setEchoMode(QLineEdit.EchoMode.Password)

            self._widgets[(ns, key)] = w
            self._types[(ns, key)]   = ftype
            form.addWidget(w)

        # optional test/connect action button + status line
        action = sec.get("action")
        if isinstance(action, dict) and callable(action.get("run")):
            form.addSpacing(2)
            ab = QPushButton(str(action.get("label") or "TESTAR"))
            ab.setFixedHeight(30)
            ab.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
            ab.setCursor(Qt.CursorShape.PointingHandCursor)
            ab.setStyleSheet(f"""
                QPushButton {{ background: {C.DARK}; color: {C.PRI};
                    border: 1px solid {C.PRI_DIM}; border-radius: 3px; }}
                QPushButton:hover {{ background: {C.PRI_GHO}; border-color: {C.PRI}; }}
            """)
            ab.clicked.connect(lambda _=False, n=ns: self._run_action(n))
            form.addWidget(ab)

        status = self._lbl("", 8, color=C.TEXT_DIM)
        self._status_labels[ns] = status
        form.addWidget(status)

        line = QFrame(); line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet(f"color: {C.BORDER}; margin: 4px 0;")
        form.addWidget(line)

    def _style_toggle(self, btn: QPushButton):
        on = btn.isChecked()
        btn.setText("ATIVADO" if on else "DESATIVADO")
        if on:
            btn.setStyleSheet(f"QPushButton {{ background: {C.PRI_GHO}; color: {C.PRI}; "
                              f"border: 1px solid {C.PRI}; border-radius: 3px; }}")
        else:
            btn.setStyleSheet(f"QPushButton {{ background: transparent; color: {C.TEXT_MED}; "
                              f"border: 1px solid {C.BORDER}; border-radius: 3px; }}")

    # ── data ──────────────────────────────────────────────────────────────────
    def _gather(self, ns: str) -> dict:
        out = {}
        for (n, key), w in self._widgets.items():
            if n != ns:
                continue
            t = self._types.get((n, key), "text")
            if t == "choice":
                out[key] = w.currentText()
            elif t == "toggle":
                out[key] = w.isChecked()
            else:
                out[key] = w.text().strip()
        return out

    def _save_ns(self, ns: str):
        from memory.config_manager import save_plugin_config
        save_plugin_config(ns, self._gather(ns))

    def _save_all(self):
        for sec in self._sections:
            ns = sec.get("namespace") or sec.get("plugin")
            if ns:
                self._save_ns(ns)
                lbl = self._status_labels.get(ns)
                if lbl:
                    lbl.setText("Salvo ✓")
                    lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")

    def _run_action(self, ns: str):
        sec = next((s for s in self._sections
                    if (s.get("namespace") or s.get("plugin")) == ns), None)
        if not sec:
            return
        run_fn = (sec.get("action") or {}).get("run")
        if not callable(run_fn):
            return
        self._save_ns(ns)                 # persist what the user typed before testing
        values = self._gather(ns)
        lbl = self._status_labels.get(ns)
        if lbl:
            lbl.setText("Testando…")
            lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")

        def worker():
            try:
                res = run_fn(values)
                if isinstance(res, tuple) and len(res) == 2:
                    ok, msg = bool(res[0]), str(res[1])
                else:
                    ok, msg = bool(res), str(res)
            except Exception as e:
                ok, msg = False, str(e)
            self._test_done.emit(ns, ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _on_test_done(self, ns: str, ok: bool, msg: str):
        lbl = self._status_labels.get(ns)
        if not lbl:
            return
        lbl.setText(msg)
        color = C.PRI
        lbl.setStyleSheet(f"color: {color}; background: transparent;")


class RemoteKeyOverlay(QWidget):
    """Floating overlay — QR code for instant phone pairing + manual key fallback."""

    closed = pyqtSignal()

    _OW, _OH = 400, 465

    def __init__(self, url: str, key: str, auto_login_url: str = "",
                 manual_url: str = "", expiry_secs: int = 600, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            RemoteKeyOverlay {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-radius: 14px;
            }}
        """)
        self._expiry          = time.time() + expiry_secs
        self._on_new_key      = None
        self._auto_login_url  = auto_login_url
        self._manual_url      = manual_url or url

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 16, 24, 16)
        lay.setSpacing(5)

        def _lbl(txt, fs=9, bold=False, color=C.PRI,
                 align=Qt.AlignmentFlag.AlignCenter):
            w = QLabel(txt)
            w.setAlignment(align)
            w.setFont(QFont("Courier New", fs,
                            QFont.Weight.Bold if bold else QFont.Weight.Normal))
            w.setStyleSheet(f"color: {color}; background: transparent;")
            w.setWordWrap(True)
            return w

        lay.addWidget(_lbl("◈  ACESSO REMOTO", 12, True))
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 1px 0;")
        lay.addWidget(sep)

        # ── QR code ───────────────────────────────────────────────────────────
        self._qr_label = QLabel()
        self._qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._qr_label.setFixedSize(176, 176)
        self._qr_label.setStyleSheet(
            "background: white; border-radius: 10px; padding: 4px;"
        )
        qr_row = QHBoxLayout()
        qr_row.addStretch()
        qr_row.addWidget(self._qr_label)
        qr_row.addStretch()
        lay.addLayout(qr_row)

        self._update_qr(auto_login_url)

        lay.addWidget(_lbl("Escaneie com a câmera do celular para conectar", 8, color=C.TEXT_DIM))

        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"color: {C.BORDER}; margin: 1px 0;")
        lay.addWidget(sep2)

        lay.addWidget(_lbl("Ou digite manualmente:", 7, color=C.TEXT_DIM,
                           align=Qt.AlignmentFlag.AlignLeft))

        self._url_lbl = QLabel(self._manual_url)
        self._url_lbl.setFont(QFont("Courier New", 8))
        self._url_lbl.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent;")
        self._url_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._url_lbl.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self._url_lbl)

        self._key_lbl = QLabel(key)
        self._key_lbl.setFont(QFont("Courier New", 28, QFont.Weight.Bold))
        self._key_lbl.setStyleSheet(f"""
            color: {C.ACC};
            background: {C.PANEL2};
            border: 1px solid {C.BORDER_B};
            border-radius: 8px;
            padding: 6px 4px;
            letter-spacing: 10px;
        """)
        self._key_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._key_lbl)

        self._timer_lbl = QLabel()
        self._timer_lbl.setFont(QFont("Courier New", 8))
        self._timer_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        self._timer_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self._timer_lbl)

        btn_row = QHBoxLayout(); btn_row.setSpacing(8)
        new_btn = QPushButton("NOVA CHAVE")
        new_btn.setFixedHeight(32)
        new_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setStyleSheet(f"""
            QPushButton {{
                background: {C.PANEL}; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 5px;
            }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border: 1px solid {C.PRI}; }}
        """)
        new_btn.clicked.connect(self._refresh_key)
        btn_row.addWidget(new_btn)

        close_btn = QPushButton("FECHAR")
        close_btn.setFixedHeight(32)
        close_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 5px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
        """)
        close_btn.clicked.connect(self._do_close)
        btn_row.addWidget(close_btn)
        lay.addLayout(btn_row)

        self._ctimer = QTimer(self)
        self._ctimer.timeout.connect(self._tick)
        self._ctimer.start(1000)
        self._tick()

    def set_new_key_callback(self, fn) -> None:
        self._on_new_key = fn

    def _update_qr(self, url: str) -> None:
        if not url:
            self._qr_label.setText("—")
            return
        try:
            import qrcode as _qrmod
            from io import BytesIO
            qr = _qrmod.QRCode(
                box_size=5, border=2,
                error_correction=_qrmod.constants.ERROR_CORRECT_M,
            )
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = BytesIO()
            img.save(buf, format="PNG")
            px = QPixmap()
            px.loadFromData(buf.getvalue())
            self._qr_label.setPixmap(
                px.scaled(170, 170,
                          Qt.AspectRatioMode.KeepAspectRatio,
                          Qt.TransformationMode.SmoothTransformation)
            )
        except ImportError:
            self._qr_label.setText("pip install\nqrcode[pil]")
            self._qr_label.setFont(QFont("Courier New", 8))
            self._qr_label.setStyleSheet(
                f"color: {C.TEXT_DIM}; background: white; border-radius: 10px; padding: 4px;"
            )
        except Exception:
            self._qr_label.setText(url[:28])
            self._qr_label.setFont(QFont("Courier New", 7))
            self._qr_label.setStyleSheet(
                f"color: {C.PRI}; background: white; border-radius: 10px; padding: 4px;"
            )

    def _tick(self):
        remaining = max(0, int(self._expiry - time.time()))
        m, s = divmod(remaining, 60)
        self._timer_lbl.setText(f"Chave expira em  {m:02d}:{s:02d}")
        if remaining == 0:
            self._do_close()

    def mark_connected(self) -> None:
        """Call from any thread when a phone successfully connects."""
        self._ctimer.stop()
        self._key_lbl.setText("CONECTADO")
        self._key_lbl.setStyleSheet(f"""
            color: {C.GREEN};
            background: {C.PRI_GHO};
            border: 2px solid {C.PRI};
            border-radius: 8px;
            padding: 6px 4px;
            letter-spacing: 4px;
        """)
        self._qr_label.setText("✓")
        self._qr_label.setFont(QFont("Courier New", 54, QFont.Weight.Bold))
        self._qr_label.setStyleSheet(
            f"color: {C.PRI}; background: {C.PRI_GHO}; border-radius: 10px;"
        )
        self._timer_lbl.setText("Celular conectado — JARVIS pronto")
        self._timer_lbl.setStyleSheet(f"color: {C.GREEN}; background: transparent;")

    def _refresh_key(self):
        if self._on_new_key:
            result = self._on_new_key()
            if result:
                url    = result[0]
                key    = result[1]
                auto   = result[2] if len(result) >= 3 else ""
                manual = result[3] if len(result) >= 4 else url
                self._manual_url     = manual or url
                self._url_lbl.setText(self._manual_url)
                self._key_lbl.setText(key)
                self._auto_login_url = auto
                self._update_qr(auto or url)
                self._expiry = time.time() + 600
                self._key_lbl.setStyleSheet(f"""
                    color: {C.ACC};
                    background: {C.PANEL2};
                    border: 1px solid {C.BORDER_B};
                    border-radius: 8px;
                    padding: 6px 4px;
                    letter-spacing: 10px;
                """)
                self._timer_lbl.setStyleSheet(
                    f"color: {C.TEXT_MED}; background: transparent;"
                )
                self._ctimer.start(1000)
                self._tick()

    def _do_close(self):
        self._ctimer.stop()
        self.hide()
        self.closed.emit()



class _MinimalSettingsPanel(QFrame):
    """Clean settings card for the particle-sphere UI (jarvis-main style)."""

    closed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("minSettings")
        self.setStyleSheet(f"""
            QFrame#minSettings {{
                background: {C.PANEL};
                border: 1px solid {C.BORDER};
                border-radius: 18px;
            }}
            QLabel#minTitle {{
                color: {C.TEXT};
                font-size: 14px;
                font-weight: 600;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
                letter-spacing: 0.06em;
                background: transparent;
            }}
            QLabel#minSub {{
                color: {C.TEXT_DIM};
                font-size: 11px;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
                background: transparent;
            }}
            QPushButton.minRow {{
                background: {C.PANEL2};
                border: 1px solid {C.BORDER};
                border-radius: 12px;
                color: {C.TEXT};
                text-align: left;
                padding: 12px 14px;
                font-size: 13px;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
            }}
            QPushButton.minRow:hover {{
                background: {C.PRI_GHO};
                border: 1px solid {C.BORDER_B};
                color: {C.WHITE};
            }}
            QPushButton#minClose {{
                background: transparent;
                border: 0;
                color: {C.TEXT_DIM};
                font-size: 16px;
                border-radius: 14px;
            }}
            QPushButton#minClose:hover {{
                color: {C.TEXT};
                background: {C.PRI_GHO};
            }}
        """)
        self.setFixedWidth(340)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 18)
        lay.setSpacing(8)

        top = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        t = QLabel("CONFIGURAÇÕES")
        t.setObjectName("minTitle")
        s = QLabel("Ajustes da interface e do assistente")
        s.setObjectName("minSub")
        title_col.addWidget(t)
        title_col.addWidget(s)
        top.addLayout(title_col, 1)
        self.btn_close = QPushButton("✕")
        self.btn_close.setObjectName("minClose")
        self.btn_close.setFixedSize(28, 28)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        top.addWidget(self.btn_close, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        lay.addSpacing(6)

        def row(text: str) -> QPushButton:
            b = QPushButton(text)
            b.setProperty("class", "minRow")
            b.setStyleSheet("")  # use parent class rule via object
            b.setObjectName("")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(44)
            # force class style
            b.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PANEL2};
                    border: 1px solid {C.BORDER};
                    border-radius: 12px;
                    color: {C.TEXT};
                    text-align: left;
                    padding: 12px 14px;
                    font-size: 13px;
                    font-family: "Segoe UI", Inter, system-ui, sans-serif;
                }}
                QPushButton:hover {{
                    background: {C.PRI_GHO};
                    border: 1px solid {C.BORDER_B};
                    color: {C.WHITE};
                }}
            """)
            lay.addWidget(b)
            return b

        self.btn_voice = row("🎙   Voz do assistente")
        self.btn_audio = row("🔊   Microfone e áudio")
        self.btn_hud = row("●   Estilo da esfera")
        self.btn_ptt = row("⌨   Push-to-talk")
        self.btn_wake = row("😴   Wake word / espera")
        self.btn_plugins = row("🧩   Plugins e automações")
        self.btn_remote = row("📱   Acesso remoto")
        self.btn_full_ui = row("▦   Interface completa")

        self.btn_close.clicked.connect(self._close)

    def _close(self):
        self.hide()
        self.closed.emit()

    def refresh_labels(self, win):
        """Update dynamic labels from current config."""
        try:
            from memory.config_manager import (
                get_voice, get_push_to_talk_enabled, get_hud_style, get_assistant_name,
            )
            voice = get_voice()
            ptt = get_push_to_talk_enabled()
            hud = get_hud_style()
            name = get_assistant_name()
        except Exception:
            voice, ptt, hud, name = "—", False, "particles", "JARVIS"

        hud_names = {
            "particles": "Partículas",
            "globe": "Holograma 3D",
            "face": "Rosto",
            "core": "Núcleo",
        }
        self.btn_voice.setText(f"🎙   Voz — {voice}")
        self.btn_ptt.setText(f"⌨   Push-to-talk — {'ligado' if ptt else 'desligado'}")
        self.btn_hud.setText(f"●   Estilo — {hud_names.get(hud, hud)}")
        self.btn_full_ui.setText("▦   Mostrar interface completa")

    def reposition(self):
        p = self.parentWidget()
        if not p:
            return
        self.adjustSize()
        w, h = self.sizeHint().width(), min(self.sizeHint().height() + 8, p.height() - 40)
        self.setFixedHeight(min(h + 20, p.height() - 32))
        self.setGeometry(
            max(12, p.width() - w - 24),
            60,
            w,
            self.height(),
        )

    def hideEvent(self, e):
        super().hideEvent(e)
        self.closed.emit()



class BiometricsBootOverlay(QWidget):
    """Full-window modal: face scanner → voice waveform → access granted.

    Thread-safe updates via set_phase / set_level signals from boot_biometrics
    running on the runner thread. Retry uses a threading.Event.
    """
    phase_sig = pyqtSignal(str, str, float)   # phase, status, progress
    level_sig = pyqtSignal(float)             # mic level 0..1
    frame_sig = pyqtSignal(bytes)             # optional jpeg preview

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            BiometricsBootOverlay {{
                background: {C.DARK};
                border: 1px solid {C.PRI};
            }}
        """)
        self._retry_event = None
        self._retry_ok = False
        self._wave = [0.0] * 48

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 28, 28, 28)
        root.setSpacing(14)

        title = QLabel("◈  VERIFICAÇÃO BIOMÉTRICA")
        title.setFont(QFont("Courier New", 12, QFont.Weight.Bold))
        title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(title)

        self._status = QLabel("Preparando…")
        self._status.setFont(QFont("Courier New", 10))
        self._status.setStyleSheet(f"color: {C.TEXT}; background: transparent;")
        self._status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        self._progress = QProgressBar()
        self._progress.setRange(0, 100)
        self._progress.setValue(0)
        self._progress.setTextVisible(False)
        self._progress.setFixedHeight(8)
        self._progress.setStyleSheet(f"""
            QProgressBar {{
                background: {C.DARK};
                border: 1px solid {C.PRI};
                border-radius: 3px;
            }}
            QProgressBar::chunk {{
                background: {C.PRI};
                border-radius: 2px;
            }}
        """)
        root.addWidget(self._progress)

        # Face preview area
        self._preview = QLabel()
        self._preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._preview.setMinimumHeight(180)
        self._preview.setStyleSheet(
            f"background: {C.DARK}; border: 1px dashed {C.PRI}; border-radius: 8px;"
            f"color: {C.TEXT_DIM};"
        )
        self._preview.setText("◈ scanner facial")
        root.addWidget(self._preview, stretch=1)

        # Waveform canvas (simple bars)
        self._wave_lbl = QLabel()
        self._wave_lbl.setFixedHeight(56)
        self._wave_lbl.setStyleSheet(f"background: {C.DARK}; border-radius: 6px;")
        self._wave_lbl.setVisible(False)
        root.addWidget(self._wave_lbl)

        self._hint = QLabel("")
        self._hint.setFont(QFont("Courier New", 8))
        self._hint.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        self._hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        self._retry_btn = QPushButton("Tentar Novamente")
        self._retry_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._retry_btn.setStyleSheet(f"""
            QPushButton {{
                color: {C.DARK}; background: {C.PRI}; border: none;
                padding: 8px 18px; border-radius: 4px; font-weight: bold;
            }}
            QPushButton:hover {{ background: {C.ACCENT if hasattr(C, 'ACCENT') else C.PRI}; }}
        """)
        self._retry_btn.clicked.connect(self._on_retry)
        self._retry_btn.setVisible(False)
        btn_row.addWidget(self._retry_btn)
        btn_row.addStretch()
        root.addLayout(btn_row)

        self.phase_sig.connect(self._apply_phase)
        self.level_sig.connect(self._apply_level)
        self.frame_sig.connect(self._apply_frame)
        self.hide()

    def _on_retry(self) -> None:
        self._retry_ok = True
        self._retry_btn.setVisible(False)
        self._status.setText("Reiniciando verificação…")
        self._status.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        if self._retry_event is not None:
            self._retry_event.set()

    def _apply_phase(self, phase: str, status: str, progress: float) -> None:
        self._status.setText(status or phase)
        self._progress.setValue(int(max(0.0, min(1.0, progress)) * 100))
        phase = (phase or "").lower()
        if phase == "face":
            self._preview.setVisible(True)
            self._wave_lbl.setVisible(False)
            self._hint.setText("Mantenha o rosto centralizado na câmera")
            self._retry_btn.setVisible(False)
            self._status.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        elif phase == "voice":
            self._preview.setVisible(False)
            self._wave_lbl.setVisible(True)
            self._hint.setText("Fale a frase-chave com clareza")
            self._retry_btn.setVisible(False)
            self._status.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        elif phase == "done":
            self._preview.setVisible(True)
            self._preview.setText("✓  ACESSO LIBERADO")
            self._wave_lbl.setVisible(False)
            self._hint.setText("")
            self._retry_btn.setVisible(False)
            self._status.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        elif phase == "failed":
            self._retry_btn.setVisible(True)
            self._hint.setText("Iluminação, ruído ou posicionamento podem afetar a leitura")
            self._status.setStyleSheet(f"color: {C.TEXT_BAD}; background: transparent;")

    def _apply_level(self, level: float) -> None:
        level = max(0.0, min(1.0, float(level)))
        self._wave = self._wave[1:] + [level]
        # Draw simple bar pixmap
        w, h = max(200, self._wave_lbl.width()), 56
        px = QPixmap(w, h)
        px.fill(QColor(C.DARK))
        painter = QPainter(px)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        n = len(self._wave)
        bar_w = max(2, w // n - 1)
        for i, v in enumerate(self._wave):
            bh = int(v * (h - 8))
            painter.fillRect(
                i * (bar_w + 1) + 2,
                h - 4 - bh,
                bar_w,
                bh,
                QColor(C.PRI),
            )
        painter.end()
        self._wave_lbl.setPixmap(px)

    def _apply_frame(self, img_bytes: bytes) -> None:
        px = QPixmap()
        if px.loadFromData(img_bytes) and not px.isNull():
            scaled = px.scaled(
                self._preview.width() - 8,
                self._preview.height() - 8,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._preview.setPixmap(scaled)

    def set_phase(self, phase: str, status: str, progress: float = 0.0) -> None:
        self.phase_sig.emit(str(phase), str(status), float(progress))

    def set_level(self, level: float) -> None:
        self.level_sig.emit(float(level))

    def show_frame(self, img_bytes: bytes) -> None:
        self.frame_sig.emit(bytes(img_bytes))

    def arm_retry(self, event) -> None:
        """Called from boot thread before waiting."""
        self._retry_event = event
        self._retry_ok = False
        self.phase_sig.emit("failed", self._status.text(), 0.0)

    def wait_retry(self, reason: str, timeout: float = 120.0) -> bool:
        import threading
        ev = threading.Event()
        self._retry_event = ev
        self._retry_ok = False
        self.phase_sig.emit("failed", reason, 0.0)
        # Show button on GUI thread
        self.phase_sig.emit("failed", reason, 0.0)
        ok = ev.wait(timeout=timeout)
        return bool(ok and self._retry_ok)



class MainWindow(QMainWindow):
    _log_sig        = pyqtSignal(str)
    _state_sig      = pyqtSignal(str)
    _content_sig    = pyqtSignal(str, str)   # (title, text) — thread-safe content display
    _reconfig_sig   = pyqtSignal()           # trigger setup overlay from any thread
    _camera_sig     = pyqtSignal(bytes)      # show camera frame preview (small overlay)
    _cam_stream_sig = pyqtSignal(bool)       # True=start live stream, False=stop
    _cam_frame_sig  = pyqtSignal(bytes)      # live camera frame → HUD area
    _video_open_sig  = pyqtSignal(str, str, bool, str)  # video, title, muted, audio
    _wake_btns_sig   = pyqtSignal()          # wake state resolved off-thread
    _video_close_sig = pyqtSignal()
    _video_mute_sig  = pyqtSignal(bool)
    _clipboard_sig  = pyqtSignal(str)        # clipboard text changed (thread-safe)
    _confirm_sig    = pyqtSignal(str, str)   # (title, detail) — irreversible-action gate
    _confirm_hide_sig = pyqtSignal()
    _update_review_sig = pyqtSignal(str, str, object)  # title, summary, reviewed files
    _wake_dl_sig    = pyqtSignal(bool, str)  # wake-word install finished (ok, message)
    _quiz_sig       = pyqtSignal(str, object, object)  # (topic, questions, grader)
    _quiz_hide_sig  = pyqtSignal()
    _review_sig     = pyqtSignal(str, str, object, object)  # document review payload
    _password_prompt_sig = pyqtSignal(object, object)  # (threading.Event, result dict)
    _startup_password_sig = pyqtSignal(object, object)  # (threading.Event, result dict)
    _shutdown_sig = pyqtSignal()
    _ui_call_sig = pyqtSignal(object, object, object)  # (callable, event, result dict)

    def __init__(self, face_path: str):
        super().__init__()
        global _ACTIVE_MAIN_WINDOW
        _ACTIVE_MAIN_WINDOW = self
        self._face_path = face_path

        # Load customization from config
        _cfg = _read_full_config()
        self._assistant_name: str = (_cfg.get("assistant_name") or "J.A.R.V.I.S.").strip()
        _display = self._assistant_name.upper()

        # Apply the saved complete UI palette BEFORE panels/stylesheets are built.
        # Themes live in config/ui_theme.json, separate from API credentials.
        _saved_palette = load_saved_ui_palette()
        if _saved_palette:
            apply_ui_palette(_saved_palette)

        self.setWindowTitle(f"{_display} — {APP_VERSION}")

        self._bio_overlay = BiometricsBootOverlay(self)
        self._bio_overlay.hide()
        # Icon + App ID so Windows groups the app correctly for the taskbar pin
        try:
            ico = CONFIG_DIR / "jarvis.ico"
            if not ico.exists():
                self._build_jarvis_icon(ico)
            if ico.exists():
                self.setWindowIcon(QIcon(str(ico)))
        except Exception:
            pass
        if _OS == "Windows":
            try:
                import ctypes
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                    "Guilherme.MarkLVI.JARVIS.1")
            except Exception:
                pass
        self.setMinimumSize(_MIN_W, _MIN_H)
        self.resize(_DEFAULT_W, _DEFAULT_H)

        screen = QApplication.primaryScreen().availableGeometry()
        self.move(
            (screen.width()  - _DEFAULT_W) // 2,
            (screen.height() - _DEFAULT_H) // 2,
        )

        self.on_text_command   = None
        self.on_remote_clicked = None   # callable: () -> (url, key) | None
        self.on_interrupt      = None   # callable: () -> None — stop JARVIS mid-speech
        self.on_voice_change   = None   # callable: () -> None — rebuild session with new voice
        self.on_audio_device_change = None  # callable: () -> None — reopen audio streams
        self._confirm_overlay  = None   # live ConfirmBanner, if one is on screen
        self._update_review_overlay = None
        self.get_plugins       = None   # callable: () -> list[dict], set by JarvisLive
        self.get_plugin_settings = None # callable: () -> list[dict] settings schemas, set by JarvisLive
        self.on_wake_toggle    = None   # callable: (enable: bool) -> str, set by JarvisLive
        self.on_wake_manual    = None   # callable: () -> None — manual sleep/wake
        self.on_push_to_talk   = None   # callable: (enable: bool) -> str scope
        self.ptt_hold          = None   # callable: (held: bool) -> None — windowed chord
        self.wake_get_state    = None   # callable: () -> dict {enabled, awake, ready}
        self._muted            = False
        self._current_file: str | None = None
        self._remote_overlay: RemoteKeyOverlay | None = None
        self._customize_overlay: CustomizeOverlay | None = None

        central = QWidget()
        central.setStyleSheet(f"background: {C.BG};")
        self.setCentralWidget(central)

        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._header = self._build_header()
        root.addWidget(self._header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        self._left_panel = self._build_left_panel()
        body.addWidget(self._left_panel, stretch=0)

        # Center column: HUD + resizable content panel via QSplitter
        self.hud = HudCanvas(face_path, _display)
        self.hud.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self._content_panel = self._build_content_panel()
        self._quiz_panel = self._build_quiz_panel()

        # Live camera container — replaces HUD when camera stream is active
        _cam_cont = QWidget()
        _cam_cont.setStyleSheet(f"background: {C.BG};")
        _cam_v = QVBoxLayout(_cam_cont)
        _cam_v.setContentsMargins(0, 0, 0, 0)
        _cam_v.setSpacing(0)
        _cam_hdr = QHBoxLayout()
        _cam_hdr.setContentsMargins(8, 5, 8, 5)
        _cam_title = QLabel("◈  CÂMERA AO VIVO")
        _cam_title.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        _cam_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _cam_hdr.addWidget(_cam_title)
        _cam_hdr.addStretch()
        _cam_x = QPushButton("✕  FECHAR")
        _cam_x.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        _cam_x.setCursor(Qt.CursorShape.PointingHandCursor)
        _cam_x.setStyleSheet(f"""
            QPushButton {{
                color: {C.TEXT_DIM}; background: transparent;
                border: none; padding: 2px 6px;
            }}
            QPushButton:hover {{ color: {C.PRI}; }}
        """)
        _cam_x.clicked.connect(self.stop_camera_stream)
        _cam_hdr.addWidget(_cam_x)
        _cam_v.addLayout(_cam_hdr)
        self._cam_live_lbl = QLabel()
        self._cam_live_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._cam_live_lbl.setStyleSheet("background: transparent;")
        self._cam_live_lbl.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        _cam_v.addWidget(self._cam_live_lbl, stretch=1)

        # ── Video surface ────────────────────────────────────────────────
        # Built exactly like the camera page above and stacked beside it,
        # because it is the same idea: something takes the centre of the HUD
        # for a while and then gives it back. Sharing the stack rather than
        # inventing a second mechanism means the avatar, the camera and a video
        # can never be on screen at once.
        self._video_split = False        # is the sound a separate stream?
        self._video_auto_muted = False   # did JARVIS close the mic, or the user?
        # A plain flag rather than reading the widget. video_is_playing() is
        # called from plugin threads, and reading a widget's state from one is
        # not something to rely on; an attribute is.
        self._video_on = False
        self._video_cont = QWidget()
        self._video_cont.setStyleSheet(f"background: {C.BG};")
        _vid_v = QVBoxLayout(self._video_cont)
        _vid_v.setContentsMargins(8, 6, 8, 8)
        _vid_v.setSpacing(4)

        _vid_hdr = QHBoxLayout()
        self._video_title = QLabel("▶  VÍDEO")
        self._video_title.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        self._video_title.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        _vid_hdr.addWidget(self._video_title)
        _vid_hdr.addStretch()

        def _vid_btn(text: str) -> QPushButton:
            b = QPushButton(text)
            b.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(f"""
                QPushButton {{
                    color: {C.TEXT_DIM}; background: transparent;
                    border: none; padding: 2px 6px;
                }}
                QPushButton:hover {{ color: {C.PRI}; }}
            """)
            return b

        # Muted is the default and the button says so, because a soundtrack
        # talking over JARVIS is the one way this feature could make the
        # assistant worse rather than better.
        self._video_mute_btn = _vid_btn("SOM: MUDO")
        self._video_mute_btn.clicked.connect(self._toggle_video_mute)
        _vid_hdr.addWidget(self._video_mute_btn)

        _vid_x = _vid_btn("✕  FECHAR")
        _vid_x.clicked.connect(self.stop_video)
        _vid_hdr.addWidget(_vid_x)
        _vid_v.addLayout(_vid_hdr)

        if HAVE_VIDEO:
            # A GRAPHICS ITEM, NOT A QVideoWidget.
            #
            # QVideoWidget gets a native window of its own, and a native window
            # is painted by the compositor above every ordinary widget that
            # shares the screen with it — so the settings drawer opened
            # *underneath* the video and raise_() could not help, because the
            # two are not in the same painting order at all. A video item drawn
            # into a QGraphicsView goes through Qt's own painter like any other
            # widget, and anything laid over it stays over it.
            self._video_scene = QGraphicsScene(self)
            self._video_item = QGraphicsVideoItem()
            self._video_scene.addItem(self._video_item)
            self._video_widget = QGraphicsView(self._video_scene)
            self._video_widget.setStyleSheet(f"background: {C.BG}; border: none;")
            self._video_widget.setFrameShape(QGraphicsView.Shape.NoFrame)
            self._video_widget.setHorizontalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._video_widget.setVerticalScrollBarPolicy(
                Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            self._video_widget.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            _vid_v.addWidget(self._video_widget, stretch=1)

            self._video_audio = QAudioOutput()
            self._video_audio.setMuted(True)
            self._video_player = QMediaPlayer()
            self._video_player.setVideoOutput(self._video_item)
            # Keep the picture filling the view as the window is resized.
            self._video_item.nativeSizeChanged.connect(self._fit_video)
            self._video_player.setAudioOutput(self._video_audio)
            self._video_player.errorOccurred.connect(self._on_video_error)

            # A SECOND player, for sound that arrives separately.
            #
            # YouTube no longer serves a single stream carrying both picture and
            # sound — not for new uploads and not for old ones; checked against
            # three videos including the oldest on the site, and every one of
            # them offered zero combined formats. Picture and sound are two
            # URLs, so they are two players, started together and nudged back
            # into line by the timer below.
            #
            # A local file or a direct video URL still uses the first player
            # alone: one stream, one player, nothing to synchronise.
            self._video_sound = QMediaPlayer()
            self._video_sound_out = QAudioOutput()
            self._video_sound_out.setMuted(True)
            self._video_sound.setAudioOutput(self._video_sound_out)

            self._video_sync = QTimer(self)
            self._video_sync.setInterval(1000)
            self._video_sync.timeout.connect(self._sync_video_sound)
        else:
            self._video_scene = None
            self._video_item = None
            self._video_widget = None
            self._video_player = None
            self._video_audio = None
            self._video_sound = None
            self._video_sound_out = None
            self._video_sync = None
            _miss = QLabel("A reprodução de vídeo não está disponível nesta instalação do Qt.")
            _miss.setAlignment(Qt.AlignmentFlag.AlignCenter)
            _miss.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
            _vid_v.addWidget(_miss, stretch=1)

        # Stack: 0 = animated HUD, 1 = live camera, 2 = video
        self._hud_cam_stack = QStackedWidget()
        self._hud_cam_stack.addWidget(self.hud)
        self._hud_cam_stack.addWidget(_cam_cont)
        self._hud_cam_stack.addWidget(self._video_cont)

        self._center_split = QSplitter(Qt.Orientation.Vertical)
        self._center_split.setStyleSheet(f"""
            QSplitter::handle {{
                background: {C.BORDER};
                height: 4px;
            }}
            QSplitter::handle:hover {{
                background: {C.PRI_DIM};
            }}
        """)
        self._center_split.addWidget(self._hud_cam_stack)
        self._center_split.addWidget(self._content_panel)
        self._center_split.addWidget(self._quiz_panel)
        self._center_split.setStretchFactor(0, 3)
        self._center_split.setStretchFactor(1, 1)
        self._center_split.setCollapsible(0, False)
        body.addWidget(self._center_split, stretch=5)

        self._right_panel = self._build_right_panel()
        body.addWidget(self._right_panel, stretch=0)

        root.addLayout(body, stretch=1)
        self._footer = self._build_footer()
        root.addWidget(self._footer)

        # Quick-access drawer (floating overlay, built after central widget layout is done)
        self._quick_drawer = self._build_quick_drawer()
        self._ctrl_drawer = self._build_controls_drawer()
        self._warm_wake_state()
        self._ensure_default_autostart()
        self._update_autostart_btn(self._check_autostart())
        from memory.config_manager import get_brief_enabled as _gbe
        self._update_brief_btn(_gbe())

        self._clock_tmr = QTimer(self)
        self._clock_tmr.timeout.connect(self._tick_clock)
        self._clock_tmr.start(1000)
        self._tick_clock()

        # Metric update timer
        self._metric_tmr = QTimer(self)
        self._metric_tmr.timeout.connect(self._update_metrics)
        self._metric_tmr.start(2000)
        self._update_metrics()

        self._log_sig.connect(self._log.append_log)
        self._state_sig.connect(self._apply_state)
        self._content_sig.connect(self._show_content)
        self._reconfig_sig.connect(self._show_setup)
        self._camera_sig.connect(self._show_camera_frame)
        self._confirm_sig.connect(self._show_confirm_banner)
        self._confirm_hide_sig.connect(self._hide_confirm_banner)
        self._update_review_sig.connect(self._show_update_review)
        self._cam_stream_sig.connect(self._on_cam_stream)
        self._cam_frame_sig.connect(self._on_cam_frame)
        self._wake_btns_sig.connect(self._refresh_wake_btns)
        self._video_open_sig.connect(self._on_video_open)
        self._video_close_sig.connect(self._on_video_close)
        self._video_mute_sig.connect(self._on_video_mute)
        self._clipboard_sig.connect(self._show_clipboard_panel)
        self._wake_dl_sig.connect(self._on_wake_install_done)
        self._quiz_sig.connect(self._show_quiz)
        self._quiz_hide_sig.connect(self._hide_quiz)
        self._review_sig.connect(self._show_review)
        self._password_prompt_sig.connect(self._show_password_prompt)
        self._startup_password_sig.connect(self._show_startup_password)
        self._shutdown_sig.connect(self._shutdown_application)
        self._ui_call_sig.connect(self._execute_ui_call)
        self._cam_stop = threading.Event()

        # Camera preview overlay (child of central widget, positioned in resizeEvent)
        self._cam_preview = _CameraPreview(self.centralWidget())

        # Clipboard panel (child of central widget, bottom-center)
        self._clipboard_panel = ClipboardPanel(self.centralWidget())
        self._clipboard_panel.action_requested.connect(self._on_clipboard_action)
        QApplication.clipboard().dataChanged.connect(self._on_clipboard_changed)

        self._overlay: SetupOverlay | None = None
        self._ready = self._check_config()
        if not self._ready:
            self._show_setup()

        sc_f2 = QShortcut(QKeySequence("F2"), self)
        sc_f2.activated.connect(self._toggle_drawer)
        sc_mute = QShortcut(QKeySequence("F4"), self)
        sc_mute.activated.connect(self._toggle_mute)
        sc_full = QShortcut(QKeySequence("F11"), self)
        sc_full.activated.connect(self._toggle_fullscreen)
        sc_intr = QShortcut(QKeySequence("Escape"), self)
        sc_intr.activated.connect(self._do_interrupt)

        # ── Minimal clean UI (jarvis-main style): only the particle sphere ──
        self._minimal = True
        self._min_space_down = False
        self._setup_minimal_chrome()
        self._apply_minimal_mode(True)

    # ══════════════════════════════════════════════════════════════════════
    # Minimal / jarvis-main style interface
    # ══════════════════════════════════════════════════════════════════════

    def _setup_minimal_chrome(self):
        """Floating gear, status and type field for the clean sphere layout."""
        cw = self.centralWidget()
        self._min_mouse_timer = QTimer(self)
        self._min_mouse_timer.setSingleShot(True)
        self._min_mouse_timer.timeout.connect(self._min_hide_chrome)

        self._gear_btn = QPushButton("⚙", cw)
        self._gear_btn.setFixedSize(42, 42)
        self._gear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._gear_btn.setToolTip("Configurações")
        self._gear_btn.setStyleSheet(f"""
            QPushButton {{
                background: {C.PANEL2};
                color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER};
                border-radius: 21px;
                font-size: 17px;
            }}
            QPushButton:hover {{
                color: {C.TEXT};
                background: {C.PRI_GHO};
                border: 1px solid {C.BORDER_B};
            }}
        """)
        self._gear_btn.clicked.connect(self._open_minimal_settings)
        self._gear_btn.raise_()

        self._min_status = QLabel("iniciando", cw)
        self._min_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._min_status.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._min_status.setStyleSheet(f"""
            QLabel {{
                color: {C.TEXT_MED};
                background: transparent;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
                font-size: 12px;
                font-weight: 500;
                letter-spacing: 0.32em;
            }}
        """)
        self._min_status.raise_()

        self._min_hint = QLabel(
            "Segure a barra de espaço para falar   ·   T para digitar   ·   ⚙ configurações",
            cw,
        )
        self._min_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._min_hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._min_hint.setStyleSheet(f"""
            QLabel {{
                color: {C.TEXT_DIM};
                background: transparent;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
                font-size: 12px;
            }}
        """)
        self._min_hint.raise_()

        self._min_input = QLineEdit(cw)
        self._min_input.setPlaceholderText("Digite e pressione Enter…")
        self._min_input.setStyleSheet(f"""
            QLineEdit {{
                background: {C.PANEL};
                border: 1px solid {C.BORDER};
                border-radius: 14px;
                color: {C.TEXT};
                font-size: 15px;
                font-family: "Segoe UI", Inter, system-ui, sans-serif;
                padding: 14px 18px;
                selection-background-color: {C.PRI_GHO};
            }}
            QLineEdit:focus {{
                border: 1px solid {C.BORDER_B};
                background: {C.PANEL2};
            }}
        """)
        self._min_input.hide()
        self._min_input.returnPressed.connect(self._min_send_text)
        self._min_input.raise_()

        # Settings overlay (built once, shown on demand)
        self._min_settings = _MinimalSettingsPanel(cw)
        self._min_settings.hide()
        self._min_settings.raise_()
        self._wire_minimal_settings()

        # Shortcuts
        sc_t = QShortcut(QKeySequence("T"), self)
        sc_t.activated.connect(self._min_toggle_type)
        sc_h = QShortcut(QKeySequence("H"), self)
        sc_h.activated.connect(self._toggle_minimal_mode)

        self._position_minimal_chrome()

    def _wire_minimal_settings(self):
        """Connect settings panel buttons to existing MainWindow actions."""
        p = self._min_settings
        p.btn_voice.clicked.connect(lambda: (p.hide(), self._open_customize_safe()))
        p.btn_audio.clicked.connect(lambda: (p.hide(), self._open_customize_safe()))
        p.btn_hud.clicked.connect(lambda: (p.hide(), self._cycle_hud_from_minimal()))
        p.btn_ptt.clicked.connect(lambda: (p.hide(), self._toggle_ptt()))
        p.btn_wake.clicked.connect(lambda: (p.hide(), self._toggle_wake_safe()))
        p.btn_plugins.clicked.connect(lambda: (p.hide(), self._open_plugins_safe()))
        p.btn_full_ui.clicked.connect(lambda: (p.hide(), self._apply_minimal_mode(False)))
        p.btn_remote.clicked.connect(lambda: (p.hide(), self._open_remote()))
        p.btn_close.clicked.connect(p.hide)
        p.closed.connect(lambda: self.setFocus())

    def _open_customize_safe(self):
        try:
            if hasattr(self, "_open_customize"):
                self._open_customize()
            elif hasattr(self, "_toggle_drawer"):
                self._toggle_drawer()
        except Exception:
            pass

    def _toggle_wake_safe(self):
        try:
            if self.on_wake_manual:
                self.on_wake_manual()
        except Exception:
            pass

    def _open_plugins_safe(self):
        try:
            if hasattr(self, "_open_plugins"):
                self._open_plugins()
            elif hasattr(self, "_toggle_controls"):
                self._toggle_controls()
        except Exception:
            pass

    def _cycle_hud_from_minimal(self):
        """Cycle HUD style but stay on particles while in minimal mode visuals."""
        try:
            self._toggle_hud_style()
        except Exception:
            pass
        # Keep particles while minimal is on — user can leave minimal with H
        if getattr(self, "_minimal", False) and hasattr(self, "hud"):
            self.hud.hud_style = "particles"
            self.hud.update()

    def _position_minimal_chrome(self):
        if not getattr(self, "_minimal", False):
            return
        cw = self.centralWidget()
        if cw is None:
            return
        W, H = max(1, cw.width()), max(1, cw.height())

        self._gear_btn.move(max(8, W - 56), 16)
        self._gear_btn.show()
        self._gear_btn.raise_()

        # Status sits under the sphere (sphere centre ~42% height in paint)
        self._min_status.setGeometry(0, int(H * 0.70), W, 30)
        self._min_status.show()
        self._min_status.raise_()

        self._min_hint.setGeometry(40, H - 52, max(1, W - 80), 28)
        self._min_hint.show()
        self._min_hint.raise_()

        if self._min_input.isVisible():
            iw = min(560, max(300, W - 80))
            self._min_input.setGeometry((W - iw) // 2, 72, iw, 50)
            self._min_input.raise_()

        if getattr(self, "_min_settings", None) and self._min_settings.isVisible():
            self._min_settings.reposition()

    def _min_hide_chrome(self):
        """Dim the gear after mouse goes idle (jarvis-main behaviour)."""
        if not getattr(self, "_minimal", False):
            return
        if getattr(self, "_min_settings", None) and self._min_settings.isVisible():
            return
        self._gear_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {C.TEXT_DIM};
                border: 0;
                border-radius: 21px;
                font-size: 18px;
            }}
            QPushButton:hover {{
                color: {C.TEXT};
                background: {C.PRI_GHO};
            }}
        """)

    def _min_show_chrome(self):
        gear = getattr(self, "_gear_btn", None)
        if not getattr(self, "_minimal", False) or gear is None:
            return
        gear.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                color: {C.TEXT_DIM};
                border: 0;
                border-radius: 21px;
                font-size: 18px;
            }}
            QPushButton:hover {{
                color: {C.TEXT};
                background: {C.PRI_GHO};
            }}
        """)
        timer = getattr(self, "_min_mouse_timer", None)
        if timer is not None:
            timer.start(2200)

    def mouseMoveEvent(self, e):
        if getattr(self, "_minimal", False):
            self._min_show_chrome()
        super().mouseMoveEvent(e)

    def keyPressEvent(self, e):
        if getattr(self, "_minimal", False) and e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            focused = self.focusWidget()
            if not isinstance(focused, QLineEdit):
                self._min_space_down = True
                self._ptt_hold(True)
                if hasattr(self, "_min_hint"):
                    self._min_hint.setText("")
                e.accept()
                return
        if getattr(self, "_minimal", False) and e.key() == Qt.Key.Key_Escape:
            if getattr(self, "_min_settings", None) and self._min_settings.isVisible():
                self._min_settings.hide()
                e.accept()
                return
            if hasattr(self, "_min_input") and self._min_input.isVisible():
                self._min_input.hide()
                self.setFocus()
                e.accept()
                return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if getattr(self, "_minimal", False) and e.key() == Qt.Key.Key_Space and not e.isAutoRepeat():
            if self._min_space_down:
                self._min_space_down = False
                self._ptt_hold(False)
                e.accept()
                return
        super().keyReleaseEvent(e)

    def _apply_minimal_mode(self, on: bool):
        """Show only the particle sphere; hide all extra chrome."""
        self._minimal = bool(on)
        if not on:
            timer = getattr(self, "_min_mouse_timer", None)
            if timer is not None:
                timer.stop()

        for attr in ("_header", "_footer", "_left_panel", "_right_panel",
                     "_content_panel", "_quiz_panel"):
            w = getattr(self, attr, None)
            if w is not None:
                w.setVisible(not on)

        # Hide floating drawers if open
        for attr in ("_quick_drawer", "_ctrl_drawer"):
            w = getattr(self, attr, None)
            if w is not None and on:
                w.hide()
                try:
                    if attr == "_quick_drawer" and hasattr(self, "_drawer_btn"):
                        self._drawer_btn.setChecked(False)
                    if attr == "_ctrl_drawer" and hasattr(self, "_ctrl_btn"):
                        self._ctrl_btn.setChecked(False)
                except Exception:
                    pass

        if hasattr(self, "_center_split") and self._center_split is not None:
            try:
                if on:
                    total = max(400, self._center_split.height())
                    self._center_split.setSizes([total, 0, 0])
                else:
                    self._center_split.setSizes([700, 250, 0])
            except Exception:
                pass

        cw = self.centralWidget()
        if cw is not None:
            cw.setStyleSheet(f"background: {C.BG};")

        for attr in ("_gear_btn", "_min_status", "_min_hint"):
            w = getattr(self, attr, None)
            if w is not None:
                w.setVisible(on)
        if hasattr(self, "_min_input") and not on:
            self._min_input.hide()
        if hasattr(self, "_min_settings") and not on:
            self._min_settings.hide()

        if on and hasattr(self, "hud"):
            try:
                from memory.config_manager import save_hud_style
                save_hud_style("particles")
            except Exception:
                pass
            self.hud.hud_style = "particles"
            self.hud._minimal_fill = True
            self.hud.update()
        elif hasattr(self, "hud"):
            self.hud._minimal_fill = False
            self.hud.update()

        self._position_minimal_chrome()

        try:
            if hasattr(self, "_log") and self._log is not None:
                self._log.append_log(
                    "SYS: Interface limpa — esfera de partículas. H restaura painéis."
                    if on else "SYS: Interface completa restaurada."
                )
        except Exception:
            pass

    def _toggle_minimal_mode(self):
        self._apply_minimal_mode(not getattr(self, "_minimal", True))

    def _open_minimal_settings(self):
        if not getattr(self, "_min_settings", None):
            return
        if self._min_settings.isVisible():
            self._min_settings.hide()
            return
        self._min_settings.refresh_labels(self)
        self._min_settings.reposition()
        self._min_settings.show()
        self._min_settings.raise_()

    def _min_toggle_type(self):
        if not getattr(self, "_minimal", False):
            return
        if self._min_input.isVisible():
            self._min_input.hide()
            self.setFocus()
        else:
            self._position_minimal_chrome()
            self._min_input.show()
            self._min_input.raise_()
            self._min_input.setFocus()
            self._min_input.selectAll()

    def _min_send_text(self):
        txt = self._min_input.text().strip()
        self._min_input.clear()
        self._min_input.hide()
        self.setFocus()
        if not txt:
            return
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(txt,), daemon=True).start()

    def _show_camera_frame(self, img_bytes: bytes):
        """Slot — display camera preview overlay (main thread)."""
        self._cam_preview.show_frame(img_bytes)
        cw = self.centralWidget()
        pw = _CameraPreview._W
        ph = self._cam_preview.height()
        self._cam_preview.setGeometry(
            cw.width() - _RIGHT_W - pw - 12,
            cw.height() - ph - 28,
            pw, ph,
        )

    # --- Live camera stream in HUD area ------------------------------------
    def _on_cam_stream(self, start: bool) -> None:
        if start:
            self._hud_cam_stack.setCurrentIndex(1)
        else:
            self._hud_cam_stack.setCurrentIndex(0)
            self._cam_live_lbl.clear()

    def _on_cam_frame(self, data: bytes) -> None:
        px = QPixmap()
        px.loadFromData(data)
        if not px.isNull():
            w, h = self._cam_live_lbl.width(), self._cam_live_lbl.height()
            if w > 1 and h > 1:
                self._cam_live_lbl.setPixmap(
                    px.scaled(w, h,
                              Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)
                )

    def start_camera_stream(self) -> None:
        self._cam_stop.clear()
        self._cam_stream_sig.emit(True)
        t = threading.Thread(target=self._cam_loop, daemon=True, name="cam-stream")
        t.start()

    def _cam_loop(self) -> None:
        try:
            import cv2
            # Reuse camera index detected by screen_processor (cached in api_keys.json)
            cam_idx = 0
            try:
                import json as _j
                cfg = _j.loads((CONFIG_DIR / "api_keys.json").read_text())
                cam_idx = int(cfg.get("camera_index", 0))
            except Exception:
                pass
            try:
                backend = cv2.CAP_DSHOW if _OS == "Windows" else cv2.CAP_ANY
            except AttributeError:
                backend = 0
            cap = cv2.VideoCapture(cam_idx, backend)
            if not cap.isOpened():
                cap = cv2.VideoCapture(0)
            if not cap.isOpened():
                return
            # warm-up frames
            for _ in range(5):
                cap.read()
            while not self._cam_stop.wait(0.033) and cap.isOpened():
                ret, frame = cap.read()
                if ret and frame is not None:
                    _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 65])
                    self._cam_frame_sig.emit(buf.tobytes())
            cap.release()
        except Exception as e:
            print(f"[Camera] Stream error: {e}")
        finally:
            self._cam_stream_sig.emit(False)

    def stop_camera_stream(self) -> None:
        self._cam_stop.set()

    # --- Video in the HUD area ---------------------------------------------
    #
    # Everything below runs on the Qt thread. Plugins and the assistant reach it
    # through the signals above, the same way every other panel is driven, so a
    # background thread never touches a widget.
    def _on_video_open(self, source: str, title: str, muted: bool,
                       audio_source: str = "") -> None:
        if not HAVE_VIDEO or not self._video_player:
            self.write_log("SYS: Reprodução de vídeo indisponível nesta instalação do Qt "
                           "install.")
            return
        # A video and the live camera cannot share the centre of the HUD.
        self._cam_stop.set()

        self._video_title.setText(f"▶  {(title or 'VÍDEO')[:44].upper()}")
        self._video_split = bool(audio_source)
        self._set_video_muted(bool(muted))

        url = (QUrl.fromLocalFile(source) if Path(source).exists()
               else QUrl(source))
        self._video_player.setSource(url)
        if self._video_split:
            self._video_sound.setSource(QUrl(audio_source))
        self._hud_cam_stack.setCurrentIndex(2)
        self._video_on = True
        # Re-run now that the video counts as playing: _set_video_muted ran
        # before this line and saw no video, so its mic check was a no-op.
        self._sync_mic_for_video()
        self._video_player.play()
        if self._video_split:
            self._video_sound.play()
            self._video_sync.start()

    def _fit_video(self, *_a) -> None:
        """Size the picture to the panel, keeping its shape."""
        if not (self._video_item and self._video_widget):
            return
        try:
            native = self._video_item.nativeSize()
            if native.isEmpty():
                return
            view = self._video_widget.viewport().size()
            scale = min(view.width() / native.width(),
                        view.height() / native.height())
            w, h = native.width() * scale, native.height() * scale
            self._video_item.setSize(QSizeF(w, h))
            self._video_scene.setSceneRect(0, 0, w, h)
            self._video_widget.centerOn(self._video_item)
        except Exception:
            pass

    def _on_video_close(self) -> None:
        if self._video_sync:
            self._video_sync.stop()
        for p in (self._video_player, self._video_sound):
            if p:
                p.stop()
                p.setSource(QUrl())
        self._video_split = False
        self._video_on = False
        self._hud_cam_stack.setCurrentIndex(0)
        self._sync_mic_for_video()      # gives the microphone back

    def _set_video_muted(self, muted: bool) -> None:
        """Silence whichever output is carrying the sound for this video."""
        muted = bool(muted)
        if self._video_audio:
            # When the sound is a separate stream this player has none, but
            # muting it too costs nothing and keeps the two paths identical.
            self._video_audio.setMuted(muted)
        if self._video_sound_out:
            self._video_sound_out.setMuted(muted)
        self._sync_video_mute_btn()
        self._sync_mic_for_video()

    def _on_video_mute(self, muted: bool) -> None:
        self._set_video_muted(muted)

    def _sync_mic_for_video(self) -> None:
        """Close the microphone while the video is making sound.

        JARVIS subtracts its OWN output from the microphone — that is what
        core/echo.py does — but a video plays through a different output
        entirely, so the guard has never heard of it and the assistant answers
        the film. There is no arrangement in which an open microphone and a
        loudspeaker in the same room do not do that.

        So the microphone closes for exactly as long as the sound is on, and
        opens again by itself the moment it goes off or the video is closed.
        Only if JARVIS closed it: a microphone the user muted themselves stays
        muted, and pressing the mute key during a video hands the decision back
        to them for good.
        """
        sound_on = bool(self._video_on and self._video_sound_out
                        and not self._video_sound_out.isMuted())
        if sound_on and not self._muted:
            self._video_auto_muted = True
            self._set_muted(True, "The video's sound is on — silence it, close "
                                  "it, or press F4 to talk. Typing still works.")
        elif not sound_on and self._video_auto_muted:
            self._video_auto_muted = False
            self._set_muted(False, "The video is quiet again.")

    def _sync_video_sound(self) -> None:
        """Keep the separate soundtrack in step with the picture.

        Two players started at the same moment do not stay together: they buffer
        independently, and measured on a real stream they were about half a
        second apart after nine seconds. So the sound is nudged back to the
        picture whenever it drifts far enough to hear — and only then, because
        correcting a smaller gap is itself audible.
        """
        if not (self._video_split and self._video_sound and self._video_player):
            return
        try:
            if self._video_player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                return
            drift = self._video_sound.position() - self._video_player.position()
            if abs(drift) > 300:
                self._video_sound.setPosition(self._video_player.position())
        except Exception:
            pass

    def _sync_video_mute_btn(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        muted = bool(out and out.isMuted())
        self._video_mute_btn.setText("SOM: MUDO" if muted else "SOM: ATIVO")

    def _toggle_video_mute(self) -> None:
        out = self._video_sound_out if self._video_split else self._video_audio
        if out:
            self._set_video_muted(not out.isMuted())

    def _on_video_error(self, *_a) -> None:
        err = ""
        try:
            err = self._video_player.errorString()
        except Exception:
            pass
        self.write_log(f"SYS: Não foi possível reproduzir o vídeo{(' — ' + err) if err else ''}.")
        self._on_video_close()

    def stop_video(self) -> None:
        self._video_close_sig.emit()

    def video_is_playing(self) -> bool:
        return bool(self._video_on)

    # ------------------------------------------------------------------
    # Icon generation — arc-reactor style, rendered with Pillow
    # ------------------------------------------------------------------
    @staticmethod
    def _build_jarvis_icon(out_path: Path) -> bool:
        """
        Render a JARVIS arc-reactor icon at 4× resolution and downsample
        for crisp results at all sizes. Saves a multi-res .ico to out_path.
        Returns True on success.
        """
        try:
            import math
            import PIL.Image
            import PIL.ImageDraw
            import PIL.ImageFilter
        except ImportError:
            return False

        CYAN   = (0, 212, 255)
        DIM    = (0, 100, 140)
        DARK   = (0, 6, 10)
        GLOW   = (0, 160, 200)
        WHITE  = (220, 240, 255)

        def _render(sz: int) -> PIL.Image.Image:
            S  = sz * 4                     # draw at 4× then downscale
            img = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            d   = PIL.ImageDraw.Draw(img)
            cx = cy = S // 2

            # ── filled background circle ──────────────────────────────────
            R = S // 2 - 2
            d.ellipse([cx-R, cy-R, cx+R, cy+R], fill=(*DARK, 255))

            # ── outer border ring ─────────────────────────────────────────
            lw = max(2, S // 40)
            d.ellipse([cx-R, cy-R, cx+R, cy+R],
                      outline=(*CYAN, 220), width=lw)

            # ── mid decorative ring ───────────────────────────────────────
            R2 = int(R * 0.72)
            d.ellipse([cx-R2, cy-R2, cx+R2, cy+R2],
                      outline=(*DIM, 180), width=max(1, lw // 2))

            # ── 6 radial spokes (hex bolt) ────────────────────────────────
            R_inner = int(R * 0.30)
            R_outer = int(R * 0.62)
            spoke_w = max(1, S // 80)
            for i in range(6):
                angle = math.radians(i * 60 - 30)
                x1 = cx + int(R_inner * math.cos(angle))
                y1 = cy + int(R_inner * math.sin(angle))
                x2 = cx + int(R_outer * math.cos(angle))
                y2 = cy + int(R_outer * math.sin(angle))
                d.line([x1, y1, x2, y2], fill=(*GLOW, 200), width=spoke_w)

            # ── 6 tick marks on outer ring ────────────────────────────────
            for i in range(6):
                angle = math.radians(i * 60)
                for dr in range(lw * 2):
                    rx = (R - lw - dr)
                    d.point(
                        [cx + int(rx * math.cos(angle)),
                         cy + int(rx * math.sin(angle))],
                        fill=(*WHITE, 220),
                    )

            # ── inner glowing ring ────────────────────────────────────────
            Ri = int(R * 0.26)
            d.ellipse([cx-Ri, cy-Ri, cx+Ri, cy+Ri],
                      outline=(*CYAN, 255), width=max(2, lw))

            # ── bright glow soft blur applied before core ─────────────────
            # (draw a slightly larger cyan circle on a separate layer)
            glow_layer = PIL.Image.new("RGBA", (S, S), (0, 0, 0, 0))
            gd = PIL.ImageDraw.Draw(glow_layer)
            Rc = int(R * 0.13)
            gd.ellipse([cx-Rc*2, cy-Rc*2, cx+Rc*2, cy+Rc*2],
                       fill=(*CYAN, 110))
            glow_layer = glow_layer.filter(PIL.ImageFilter.GaussianBlur(S // 14))
            img = PIL.Image.alpha_composite(img, glow_layer)
            d   = PIL.ImageDraw.Draw(img)

            # ── core dot ──────────────────────────────────────────────────
            d.ellipse([cx-Rc, cy-Rc, cx+Rc, cy+Rc], fill=(*WHITE, 255))

            # ── downscale to target size ──────────────────────────────────
            return img.resize((sz, sz), PIL.Image.LANCZOS)

        try:
            sizes  = [256, 128, 64, 48, 32, 16]
            frames = [_render(s) for s in sizes]
            frames[0].save(
                out_path,
                format="ICO",
                append_images=frames[1:],
                sizes=[(s, s) for s in sizes],
            )
            return True
        except Exception as e:
            print(f"[Shortcut] ⚠️  Icon generation failed: {e}")
            return False

    @staticmethod
    def _create_lnk_windows(lnk: str, target: str, args: str,
                             work_dir: str, icon_loc: str) -> None:
        """
        Create a Windows .lnk shortcut WITHOUT launching PowerShell or cmd.
        Tries win32com (pywin32) first; falls back to wscript.exe + VBScript.
        wscript.exe is a GUI-mode host — it never opens a console window.
        """
        # ── Option 1: pywin32 (pure Python COM, zero subprocess) ──────────
        try:
            from win32com.client import Dispatch   # type: ignore
            sh = Dispatch("WScript.Shell")
            sc = sh.CreateShortCut(lnk)
            sc.TargetPath       = target
            sc.Arguments        = f'"{args}"'
            sc.WorkingDirectory = work_dir
            sc.Description      = "J.A.R.V.I.S AI Assistant"
            sc.IconLocation     = icon_loc
            sc.save()
            return
        except ImportError:
            pass

        # ── Option 2: wscript.exe + VBScript (always available on Windows,
        #    GUI-mode executable — never opens a console window) ────────────
        vbs = "\n".join([
            'Set ws = CreateObject("WScript.Shell")',
            f'Set sc = ws.CreateShortcut("{lnk}")',
            f'sc.TargetPath = "{target}"',
            f'sc.Arguments = Chr(34) & "{args}" & Chr(34)',
            f'sc.WorkingDirectory = "{work_dir}"',
            'sc.Description = "J.A.R.V.I.S AI Assistant"',
            f'sc.IconLocation = "{icon_loc}"',
            'sc.Save',
        ])
        import tempfile
        fd, tmp = tempfile.mkstemp(suffix=".vbs")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(vbs)
            proc = subprocess.Popen(
                ["wscript.exe", "/nologo", tmp],
                creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
            )
            proc.wait(timeout=10)
        finally:
            try:
                os.unlink(tmp)
            except Exception:
                pass

    @staticmethod
    def _get_desktop_dir() -> Path:
        """
        Resolve the user's REAL desktop directory instead of assuming
        ~/Desktop, which breaks when:
          • OneDrive "Known Folder Move" relocates the desktop
            (C:/Users/x/OneDrive/Desktop) — very common on Win 10/11;
          • the XDG desktop is localized on Linux (~/Masaüstü,
            ~/Schreibtisch, ~/Bureau, …).
        Falls back to ~/Desktop only as a last resort.
        """
        home = Path.home()
        _os = platform.system()

        if _os == "Windows":
            # ── 1) SHGetKnownFolderPath(FOLDERID_Desktop) — the canonical
            #       answer; follows OneDrive redirection. No dependencies. ──
            try:
                import ctypes
                from ctypes import wintypes

                class _GUID(ctypes.Structure):
                    _fields_ = [("Data1", wintypes.DWORD),
                                ("Data2", wintypes.WORD),
                                ("Data3", wintypes.WORD),
                                ("Data4", ctypes.c_ubyte * 8)]

                # FOLDERID_Desktop {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
                fid = _GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                            (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9,
                                                 0x9A, 0x87, 0xC6, 0x41))
                buf = ctypes.c_wchar_p()
                if ctypes.windll.shell32.SHGetKnownFolderPath(
                        ctypes.byref(fid), 0, None, ctypes.byref(buf)) == 0:
                    p = Path(buf.value)
                    ctypes.windll.ole32.CoTaskMemFree(buf)
                    if p.is_dir():
                        return p
            except Exception:
                pass

            # ── 2) Registry: User Shell Folders (may contain %VARS%) ──────
            try:
                import winreg
                with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER,
                        r"Software\Microsoft\Windows\CurrentVersion"
                        r"\Explorer\User Shell Folders") as key:
                    val, _t = winreg.QueryValueEx(key, "Desktop")
                p = Path(os.path.expandvars(val))
                if p.is_dir():
                    return p
            except Exception:
                pass

        elif _os == "Linux":
            # ── xdg-user-dir honours localized names (~/Masaüstü, …) ──────
            try:
                out = subprocess.run(["xdg-user-dir", "DESKTOP"],
                                     capture_output=True, text=True, timeout=5)
                p = Path(out.stdout.strip())
                if out.stdout.strip() and p != home and p.is_dir():
                    return p
            except Exception:
                pass
            try:
                cfg = home / ".config" / "user-dirs.dirs"
                for line in cfg.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line.startswith("XDG_DESKTOP_DIR"):
                        val = line.split("=", 1)[1].strip().strip('"')
                        p = Path(val.replace("$HOME", str(home)))
                        if p != home and p.is_dir():
                            return p
            except Exception:
                pass

        # macOS: ~/Desktop is always the real path (localization is
        # display-only). Everything else lands here as a last resort.
        return home / "Desktop"

    def _create_desktop_shortcut(self):
        """
        Create a desktop shortcut on Windows / macOS / Linux.
        Never opens a terminal, console, or PowerShell window on any platform.
        """
        import stat as _stat
        script  = Path(__file__).resolve().parent / "main.py"
        python  = Path(sys.executable)
        desktop = self._get_desktop_dir()

        # Arc-reactor icon (.ico — also exported as .png for Linux/macOS)
        ico_path = Path(__file__).resolve().parent / "config" / "jarvis.ico"
        if not ico_path.exists():
            self._build_jarvis_icon(ico_path)

        try:
            _os = platform.system()

            # ── Windows ───────────────────────────────────────────────────────
            if _os == "Windows":
                pythonw  = python.parent / "pythonw.exe"
                target   = str(pythonw if pythonw.exists() else python)
                app_name = (self._assistant_name or "J.A.R.V.I.S").strip() or "J.A.R.V.I.S"
                safe = "".join(c for c in app_name if c not in '<>:"/\\|?*').strip() or "JARVIS"
                lnk      = str(desktop / f"{safe}.lnk")
                icon_loc = str(ico_path) if ico_path.exists() else f"{target},0"
                self._create_lnk_windows(lnk, target, str(script),
                                         str(script.parent), icon_loc)
                # Menu Iniciar — necessário para "Fixar na barra de tarefas"
                try:
                    programs = Path(os.environ.get("APPDATA", "")) / \
                        "Microsoft" / "Windows" / "Start Menu" / "Programs"
                    if programs.is_dir():
                        start_lnk = str(programs / f"{safe}.lnk")
                        self._create_lnk_windows(start_lnk, target, str(script),
                                                 str(script.parent), icon_loc)
                except Exception:
                    pass
                # Abre a pasta do atalho para facilitar o pin
                try:
                    os.startfile(desktop)  # type: ignore[attr-defined]
                except Exception:
                    pass

            # ── macOS — proper .app bundle (no Terminal window) ───────────────
            elif _os == "Darwin":
                app     = desktop / "J.A.R.V.I.S.app"
                mac_dir = app / "Contents" / "MacOS"
                res_dir = app / "Contents" / "Resources"
                mac_dir.mkdir(parents=True, exist_ok=True)
                res_dir.mkdir(exist_ok=True)

                # Launcher executable (bash — runs as background process,
                # macOS does NOT open Terminal for executables inside .app bundles)
                launcher = mac_dir / "JARVIS"
                launcher.write_text(
                    "#!/usr/bin/env bash\n"
                    f'cd "{script.parent}"\n'
                    f'exec "{python}" "{script}"\n'
                )
                launcher.chmod(launcher.stat().st_mode
                               | _stat.S_IEXEC | _stat.S_IXGRP | _stat.S_IXOTH)

                # Minimal Info.plist (required for .app recognition)
                (app / "Contents" / "Info.plist").write_text(
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
                    '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
                    '<plist version="1.0"><dict>\n'
                    '  <key>CFBundleExecutable</key><string>JARVIS</string>\n'
                    '  <key>CFBundleIdentifier</key>'
                    '<string>com.jarvis.assistant</string>\n'
                    '  <key>CFBundleName</key><string>J.A.R.V.I.S</string>\n'
                    '  <key>CFBundlePackageType</key><string>APPL</string>\n'
                    '  <key>CFBundleVersion</key><string>1.0</string>\n'
                    '</dict></plist>\n'
                )

                # Optional: copy icon as .icns (skip silently if Pillow is missing)
                try:
                    import PIL.Image
                    icns = res_dir / "AppIcon.icns"
                    PIL.Image.open(ico_path).save(icns, format="ICNS")
                    # Inject icon reference into plist
                    plist = app / "Contents" / "Info.plist"
                    txt = plist.read_text()
                    plist.write_text(
                        txt.replace(
                            '</dict></plist>',
                            '  <key>CFBundleIconFile</key>'
                            '<string>AppIcon</string>\n</dict></plist>\n',
                        )
                    )
                except Exception:
                    pass  # icon is optional

            # ── Linux — .desktop file (Terminal=false, no console) ────────────
            else:
                # Export .ico → .png for better desktop integration
                png_path = ico_path.with_suffix(".png")
                if not png_path.exists() and ico_path.exists():
                    try:
                        import PIL.Image
                        PIL.Image.open(ico_path).resize(
                            (256, 256), PIL.Image.LANCZOS
                        ).save(png_path, format="PNG")
                    except Exception:
                        png_path = ico_path  # fallback to .ico

                icon_line = f"Icon={png_path}\n" if png_path.exists() else ""
                desk = desktop / "J.A.R.V.I.S.desktop"
                desk.write_text(
                    "[Desktop Entry]\n"
                    "Name=J.A.R.V.I.S\n"
                    f"Exec={python} {script}\n"
                    f"Path={script.parent}\n"
                    "Type=Application\n"
                    "Terminal=false\n"
                    "Categories=Utility;\n"
                    + icon_line
                )
                desk.chmod(desk.stat().st_mode | 0o755)

            self._log.append_log(
                "SYS: Atalho criado na Área de Trabalho e no Menu Iniciar. "
                "Para a barra de tarefas: clique com o botão direito no atalho → "
                "Fixar na barra de tarefas."
            )
        except Exception as e:
            self._log.append_log(f"ERR: Shortcut failed — {e}")

    def _toggle_fullscreen(self):
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        try:
            self._position_minimal_chrome()
        except Exception:
            pass
        cw = self.centralWidget()
        if getattr(self, "_update_review_overlay", None) is not None \
                and self._update_review_overlay.isVisible():
            self._update_review_overlay.setGeometry(cw.rect())
        if self._overlay and self._overlay.isVisible():
            ow, oh = 460, 390
            self._overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        if self._remote_overlay and self._remote_overlay.isVisible():
            ow, oh = RemoteKeyOverlay._OW, RemoteKeyOverlay._OH
            self._remote_overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        if self._customize_overlay and self._customize_overlay.isVisible():
            ow, oh = CustomizeOverlay._OW, CustomizeOverlay._OH
            self._customize_overlay.setGeometry(
                (cw.width()  - ow) // 2,
                (cw.height() - oh) // 2,
                ow, oh,
            )
        # Camera preview — bottom-right corner of the center/HUD area
        pw = _CameraPreview._W
        ph = self._cam_preview.height() or _CameraPreview._H
        self._cam_preview.setGeometry(
            cw.width() - _RIGHT_W - pw - 12,
            cw.height() - ph - 28,
            pw, ph,
        )
        # Clipboard panel — bottom-center
        if hasattr(self, '_clipboard_panel') and self._clipboard_panel.isVisible():
            self._position_clipboard_panel()
        # Quick drawer — reposition if open
        if hasattr(self, '_quick_drawer') and self._quick_drawer.isVisible():
            self._position_quick_drawer()
        if hasattr(self, '_ctrl_drawer') and self._ctrl_drawer.isVisible():
            self._position_ctrl_drawer()
        self._fit_video()


    def _jarvisos_toggle_mode(self):
        try:
            from ui.jarvisos_hud import toggle_mode, current_mode_label
            toggle_mode()
            lbl, col = current_mode_label()
            self._mode_badge.setText(lbl)
            self._mode_badge.setStyleSheet(
                f"QPushButton {{ color: {col}; background: transparent; border: 1px solid {col};"
                f" border-radius: 4px; padding: 2px 8px; }}"
                f"QPushButton:hover {{ background: rgba(0,229,255,0.12); }}"
            )
            try:
                self._log.append_log(f"Sistema: modo alternado → {lbl}")
            except Exception:
                pass
        except Exception as e:
            try:
                self._log.append_log(f"Modo: {e}")
            except Exception:
                pass

    def _jarvisos_game_mode(self):
        try:
            from ui.jarvisos_hud import open_game_mode
            msg = open_game_mode("")
            try:
                self._log.append_log(f"Modo jogo: {msg[:200]}")
            except Exception:
                pass
        except Exception as e:
            try:
                self._log.append_log(f"Modo jogo erro: {e}")
            except Exception:
                pass

    def _jarvisos_refresh_mode_badge(self):
        try:
            from ui.jarvisos_hud import current_mode_label
            lbl, col = current_mode_label()
            if hasattr(self, "_mode_badge"):
                self._mode_badge.setText(lbl)
        except Exception:
            pass

    def _update_metrics(self):
        snap = _metrics.snapshot()

        # CPU
        cpu = snap["cpu"]
        self._bar_cpu.set_value(cpu, f"{cpu:.0f}%")

        # MEM
        mem = snap["mem"]
        self._bar_mem.set_value(mem, f"{mem:.0f}%")

        # NET
        net = snap["net"]
        if net < 1.0:
            net_str = f"{net*1024:.0f}KB/s"
        else:
            net_str = f"{net:.1f}MB/s"
        net_pct = min(100, net * 10)  # 10 MB/s = %100
        self._bar_net.set_value(net_pct, net_str)

        # GPU
        gpu = snap["gpu"]
        if gpu >= 0:
            self._bar_gpu.set_value(gpu, f"{gpu:.0f}%")
        else:
            self._bar_gpu.set_value(0, "N/A")

        # TMP
        tmp = snap["tmp"]
        if tmp >= 0:
            tmp_pct = min(100, (tmp / 100) * 100)
            self._bar_tmp.set_value(tmp_pct, f"{tmp:.0f}°C")
        else:
            self._bar_tmp.set_value(0, "N/A")

        try:
            boot_t = snap.get("boot", 0.0)
            elapsed = time.time() - boot_t if boot_t else 0.0
            h = int(elapsed // 3600)
            m = int((elapsed % 3600) // 60)
            self._uptime_lbl.setText(f"TEMPO  {h:02d}:{m:02d}")
        except Exception:
            self._uptime_lbl.setText("TEMPO  --:--")

        proc_count = snap.get("proc", -1)
        if proc_count >= 0:
            self._proc_lbl.setText(f"PROCESSOS  {proc_count}")
        else:
            self._proc_lbl.setText("PROCESSOS  --")

        # JarvisOS v2.5 — deep hardware + mode badge
        try:
            from ui.jarvisos_hud import telemetry_snapshot, current_mode_label
            hw = telemetry_snapshot()
            gpu = hw.get("gpu") or {}
            if gpu.get("temp_c") is not None and hasattr(self, "_bar_tmp"):
                tc = float(gpu["temp_c"])
                self._bar_tmp.set_value(min(100, tc), f"GPU {tc:.0f}°C")
            if gpu.get("util") is not None and hasattr(self, "_bar_gpu"):
                gu = float(gpu["util"])
                vram = gpu.get("vram_used_mb")
                vtot = gpu.get("vram_total_mb") or 6144
                if vram is not None:
                    self._bar_gpu.set_value(gu, f"{gu:.0f}% {float(vram)/1024:.1f}/{float(vtot)/1024:.1f}GB")
                else:
                    self._bar_gpu.set_value(gu, f"{gu:.0f}%")
            cpu_t = (hw.get("cpu") or {}).get("temp_c")
            if cpu_t is not None and hasattr(self, "_uptime_lbl"):
                self._uptime_lbl.setText(f"CPU {float(cpu_t):.0f}°C · " + self._uptime_lbl.text().replace("TEMPO  ", "T "))
            self._jarvisos_refresh_mode_badge()
        except Exception:
            pass


    def _build_header(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(54)
        w.setStyleSheet(f"background: {C.DARK}; border-bottom: 1px solid {C.BORDER_B};")
        lay = QHBoxLayout(w)
        lay.setContentsMargins(16, 0, 16, 0)

        def _badge(txt, color=C.TEXT_MED):
            l = QLabel(txt)
            l.setFont(QFont("Courier New", 8))
            l.setStyleSheet(f"color: {color}; background: transparent;")
            return l

        lay.addWidget(_badge(APP_VERSION, C.PRI_DIM))
        lay.addSpacing(8)
        self._drawer_btn = QPushButton("⚙")
        self._drawer_btn.setFixedSize(26, 26)
        self._drawer_btn.setFont(QFont("Courier New", 11))
        self._drawer_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._drawer_btn.setToolTip("Configurações e controles")
        self._drawer_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 4px;
            }}
            QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}
            QPushButton:checked {{ color: {C.PRI}; border-color: {C.PRI}; background: {C.PRI_GHO}; }}
        """)
        self._drawer_btn.setCheckable(True)
        self._drawer_btn.setToolTip("Configuração — opções iniciais  ·  F2 Control Center")
        self._drawer_btn.clicked.connect(self._toggle_drawer)
        lay.addWidget(self._drawer_btn)

        # JarvisOS v2.5 — mode badge + game mode
        try:
            from ui.jarvisos_hud import current_mode_label
            _mlbl, _mcol = current_mode_label()
        except Exception:
            _mlbl, _mcol = "[ OFFLINE • QWEN 2.5 CODER (RTX 4050) ]", C.PRI
        self._mode_badge = QPushButton(_mlbl)
        self._mode_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mode_badge.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._mode_badge.setStyleSheet(
            f"QPushButton {{ color: {_mcol}; background: transparent; border: 1px solid {_mcol};"
            f" border-radius: 4px; padding: 2px 8px; }}"
            f"QPushButton:hover {{ background: rgba(0,229,255,0.12); }}"
        )
        self._mode_badge.setToolTip("Clique para alternar OFFLINE (Qwen) ↔ ONLINE (Gemini)")
        self._mode_badge.clicked.connect(self._jarvisos_toggle_mode)
        lay.addWidget(self._mode_badge)
        self._game_btn = QPushButton("🎮 MODO JOGO")
        self._game_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._game_btn.setFont(QFont("Courier New", 8))
        self._game_btn.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER};"
            f" border-radius: 4px; padding: 2px 8px; }}"
            f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
        )
        self._game_btn.setToolTip("Libera VRAM da RTX 4050 e prepara jogos")
        self._game_btn.clicked.connect(self._jarvisos_game_mode)
        lay.addWidget(self._game_btn)
        self._cc_btn = QPushButton("⚙ CONTROL CENTER [F2]")
        self._cc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._cc_btn.setFont(QFont("Courier New", 8))
        self._cc_btn.setStyleSheet(
            f"QPushButton {{ color: {C.TEXT_MED}; background: transparent; border: 1px solid {C.BORDER};"
            f" border-radius: 4px; padding: 2px 8px; }}"
            f"QPushButton:hover {{ color: {C.PRI}; border-color: {C.PRI_DIM}; }}"
        )
        self._cc_btn.clicked.connect(self._toggle_drawer)
        lay.addWidget(self._cc_btn)

        # A SECOND drawer, and the split is by how often a thing is touched.
        #
        # One panel held twelve buttons: the ones you press once when you set
        # the assistant up sitting next to the ones you flick on and off every
        # day. Separating them by that — setup behind ⚙, everyday behind 🎛 —
        # is what makes each list short enough to read at a glance.
        self._ctrl_btn = QPushButton("⋮")
        self._ctrl_btn.setFixedSize(26, 26)
        self._ctrl_btn.setFont(QFont("Courier New", 11))
        self._ctrl_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._ctrl_btn.setToolTip("Controles — opções do dia a dia")
        self._ctrl_btn.setStyleSheet(self._drawer_btn.styleSheet())
        self._ctrl_btn.setCheckable(True)
        self._ctrl_btn.clicked.connect(self._toggle_controls)
        lay.addSpacing(4)
        lay.addWidget(self._ctrl_btn)
        lay.addStretch()

        mid = QVBoxLayout(); mid.setSpacing(1)
        _disp = self._assistant_name.upper()
        self._title_lbl = QLabel(_disp)
        self._title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._title_lbl.setFont(QFont("Courier New", 17, QFont.Weight.Bold))
        self._title_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        mid.addWidget(self._title_lbl)
        _sub_text = ("A Friendly Assistant"
                     if _disp in ("JARVIS", "J.A.R.V.I.S")
                     else "Assistente pessoal de IA")
        self._sub_lbl = QLabel(_sub_text)
        self._sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._sub_lbl.setFont(QFont("Courier New", 7))
        self._sub_lbl.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent;")
        mid.addWidget(self._sub_lbl)
        lay.addLayout(mid)
        lay.addStretch()

        right_col = QVBoxLayout(); right_col.setSpacing(2)
        self._clock_lbl = QLabel("00:00:00")
        self._clock_lbl.setFont(QFont("Courier New", 14, QFont.Weight.Bold))
        self._clock_lbl.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        self._clock_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._clock_lbl)
        self._date_lbl = QLabel("")
        self._date_lbl.setFont(QFont("Courier New", 7))
        self._date_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        self._date_lbl.setAlignment(Qt.AlignmentFlag.AlignRight)
        right_col.addWidget(self._date_lbl)
        lay.addLayout(right_col)
        return w

    def _tick_clock(self):
        self._clock_lbl.setText(time.strftime("%H:%M:%S"))
        self._date_lbl.setText(time.strftime("%a %d %b %Y"))

    def _build_left_panel(self) -> QWidget:
        w = QWidget()
        w.setFixedWidth(_LEFT_W)
        w.setStyleSheet(f"background: {C.DARK}; border-right: 1px solid {C.BORDER};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 10, 8, 10)
        lay.setSpacing(6)

        hdr = QLabel("◈ MONITOR DO SISTEMA")
        hdr.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI}; background: transparent; "
                          f"border-bottom: 1px solid {C.BORDER}; padding-bottom: 4px;")
        lay.addWidget(hdr)
        lay.addSpacing(2)

        self._bar_cpu = MetricBar("CPU", C.PRI)
        self._bar_mem = MetricBar("MEM", C.ACC2)
        self._bar_net = MetricBar("NET", C.GREEN)
        self._bar_gpu = MetricBar("GPU", C.ACC)
        self._bar_tmp = MetricBar("TMP", C.MUTED_C)

        for bar in [self._bar_cpu, self._bar_mem, self._bar_net,
                    self._bar_gpu, self._bar_tmp]:
            lay.addWidget(bar)

        lay.addSpacing(4)

        info_panel = QWidget()
        info_panel.setStyleSheet(
            f"background: {C.PANEL2}; border: 1px solid {C.BORDER}; border-radius: 4px;"
        )
        ip_lay = QVBoxLayout(info_panel)
        ip_lay.setContentsMargins(6, 5, 6, 5)
        ip_lay.setSpacing(3)

        self._uptime_lbl = QLabel("TEMPO  --:--")
        self._uptime_lbl.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._uptime_lbl.setStyleSheet(f"color: {C.GREEN}; background: transparent; border: none;")
        ip_lay.addWidget(self._uptime_lbl)

        self._proc_lbl = QLabel("PROCESSOS  --")
        self._proc_lbl.setFont(QFont("Courier New", 8))
        self._proc_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent; border: none;")
        ip_lay.addWidget(self._proc_lbl)

        os_name = {"Windows": "WIN", "Darwin": "macOS", "Linux": "LINUX"}.get(_OS, _OS.upper())
        os_lbl = QLabel(f"OS  {os_name}")
        os_lbl.setFont(QFont("Courier New", 8))
        os_lbl.setStyleSheet(f"color: {C.ACC2}; background: transparent; border: none;")
        ip_lay.addWidget(os_lbl)

        lay.addWidget(info_panel)
        lay.addSpacing(4)

        lay.addStretch()

        for txt, col in [
            ("AI CORE\nACTIVE",  C.GREEN),
            ("SEC\nCLEARED",     C.PRI),
            ("PROTOCOL\n" + APP_PROTOCOL,   C.TEXT_DIM),
        ]:
            lbl = QLabel(txt)
            lbl.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet(
                f"color: {col}; background: {C.PANEL2};"
                f"border: 1px solid {C.BORDER_A}; border-radius: 3px; padding: 4px;"
            )
            lay.addWidget(lbl)

        return w
    def _build_right_panel(self) -> QWidget:
        w = QWidget()
        w.setFixedWidth(_RIGHT_W)
        w.setStyleSheet(f"background: {C.DARK}; border-left: 1px solid {C.BORDER};")
        lay = QVBoxLayout(w)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)

        def _sec(txt):
            l = QLabel(f"▸ {txt}")
            l.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
            l.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
            return l

        lay.addWidget(_sec("REGISTRO DE ATIVIDADES"))
        self._log = LogWidget()
        lay.addWidget(self._log, stretch=1)

        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        lay.addWidget(sep)

        lay.addWidget(_sec("ENVIO DE ARQUIVO"))
        self._drop_zone = FileDropZone()
        self._drop_zone.file_selected.connect(self._on_file_selected)
        lay.addWidget(self._drop_zone)

        self._file_hint = QLabel("Nenhum arquivo carregado — solte ou clique acima para enviar")
        self._file_hint.setFont(QFont("Courier New", 7))
        self._file_hint.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        self._file_hint.setWordWrap(True)
        lay.addWidget(self._file_hint)

        sep2 = QFrame(); sep2.setFrameShape(QFrame.Shape.HLine)
        sep2.setStyleSheet(f"color: {C.BORDER}; margin: 2px 0;")
        lay.addWidget(sep2)

        lay.addWidget(_sec("ENTRADA DE COMANDO"))
        lay.addLayout(self._build_input_row())

        self._interrupt_btn = QPushButton("✋  INTERROMPER  [ESC]")
        self._interrupt_btn.setFixedHeight(34)
        self._interrupt_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._interrupt_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._interrupt_btn.setStyleSheet(f"""
            QPushButton {{
                background: {C.PRI_GHO}; color: {C.TEXT_BAD};
                border: 1px solid {C.MUTED_C}; border-radius: 3px;
            }}
            QPushButton:hover {{
                background: {C.PANEL2}; border: 1px solid {C.BORDER_B};
            }}
            QPushButton:pressed {{
                background: {C.PANEL2};
            }}
        """)
        self._interrupt_btn.clicked.connect(self._do_interrupt)
        lay.addWidget(self._interrupt_btn)

        self._mute_btn = QPushButton("MICROFONE ATIVO")
        self._mute_btn.setFixedHeight(30)
        self._mute_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._mute_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mute_btn.clicked.connect(self._toggle_mute)
        self._style_mute_btn()
        lay.addWidget(self._mute_btn)

        return w

    def _build_quick_drawer(self) -> QWidget:
        """Floating overlay panel shown when the ⚙ header button is toggled."""
        _BTN_STYLE_PRI = f"""
            QPushButton {{
                background: {C.DARK}; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 3px;
                text-align: left; padding: 0 8px;
            }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border-color: {C.PRI}; }}
        """
        _BTN_STYLE_DIM = f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_MED};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                text-align: left; padding: 0 8px;
            }}
            QPushButton:hover {{ color: {C.PRI}; border-color: {C.BORDER_B}; }}
        """

        self._BTN_PRI, self._BTN_DIM = _BTN_STYLE_PRI, _BTN_STYLE_DIM
        w = QWidget(self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.setStyleSheet(f"""
            QWidget#QuickDrawer {{
                background: {C.DARK};
                border: 1px solid {C.BORDER_B};
                border-top: none;
                border-radius: 0 0 6px 6px;
            }}
        """)
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(5)

        hdr = QLabel("◈ CONFIGURAÇÃO")
        hdr.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent; "
                          f"border-bottom: 1px solid {C.BORDER}; padding-bottom: 4px;")
        lay.addWidget(hdr)

        remote_btn = QPushButton("◉  CONTROLE REMOTO")
        remote_btn.setFixedHeight(30)
        remote_btn.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        remote_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remote_btn.setStyleSheet(_BTN_STYLE_PRI)
        remote_btn.clicked.connect(self._open_remote)
        lay.addWidget(remote_btn)

        sc_btn = QPushButton("⊞  ATALHO / FIXAR NA BARRA DE TAREFAS")
        sc_btn.setFixedHeight(26)
        sc_btn.setFont(QFont("Courier New", 7))
        sc_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        sc_btn.setStyleSheet(_BTN_STYLE_DIM)
        sc_btn.clicked.connect(self._create_desktop_shortcut)
        lay.addWidget(sc_btn)

        self._autostart_btn = QPushButton("◉  INICIAR COM O SISTEMA: DESATIVADO")
        self._autostart_btn.setFixedHeight(26)
        self._autostart_btn.setFont(QFont("Courier New", 7))
        self._autostart_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._autostart_btn.clicked.connect(self._toggle_autostart)
        lay.addWidget(self._autostart_btn)

        cust_btn = QPushButton("⚙  PERSONALIZAR ASSISTENTE")
        cust_btn.setFixedHeight(26)
        cust_btn.setFont(QFont("Courier New", 7))
        cust_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        cust_btn.setStyleSheet(_BTN_STYLE_DIM)
        cust_btn.clicked.connect(self._open_customize)
        lay.addWidget(cust_btn)

        audio_btn = QPushButton("♫  DISPOSITIVOS DE ÁUDIO")
        audio_btn.setFixedHeight(26)
        audio_btn.setFont(QFont("Courier New", 7))
        audio_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        audio_btn.setStyleSheet(_BTN_STYLE_DIM)
        audio_btn.clicked.connect(self._open_audio_devices)
        lay.addWidget(audio_btn)

        mem_btn = QPushButton("MEMÓRIA")
        mem_btn.setFixedHeight(26)
        mem_btn.setFont(QFont("Courier New", 7))
        mem_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        mem_btn.setStyleSheet(_BTN_STYLE_DIM)
        mem_btn.clicked.connect(self._open_memory_panel)
        lay.addWidget(mem_btn)

        plugin_btn = QPushButton("◇  PLUGINS")
        plugin_btn.setFixedHeight(26)
        plugin_btn.setFont(QFont("Courier New", 7))
        plugin_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        plugin_btn.setStyleSheet(_BTN_STYLE_DIM)
        plugin_btn.clicked.connect(self._open_plugin_manager)
        lay.addWidget(plugin_btn)

        settings_btn = QPushButton("⚙  CONFIGURAÇÕES DE PLUGINS")
        settings_btn.setFixedHeight(26)
        settings_btn.setFont(QFont("Courier New", 7))
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setStyleSheet(_BTN_STYLE_DIM)

        settings_btn.clicked.connect(self._open_plugin_settings)
        lay.addWidget(settings_btn)

        prov_btn = QPushButton("🔌  MOTOR E PROVEDORES")
        prov_btn.setFixedHeight(26)
        prov_btn.setFont(QFont("Courier New", 7))
        prov_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        prov_btn.setStyleSheet(_BTN_STYLE_DIM)
        prov_btn.clicked.connect(self._open_providers)
        lay.addWidget(prov_btn)

        w.adjustSize()
        return w

    def _build_controls_drawer(self) -> QWidget:
        """The switches that get flicked every day, in their own panel."""
        w = QWidget(self.centralWidget())
        w.setObjectName("QuickDrawer")
        w.setStyleSheet(self._quick_drawer.styleSheet())
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(5)

        hdr = QLabel("◈ CONTROLES")
        hdr.setFont(QFont("Courier New", 7, QFont.Weight.Bold))
        hdr.setStyleSheet(f"color: {C.PRI_DIM}; background: transparent; "
                          f"border-bottom: 1px solid {C.BORDER}; padding-bottom: 4px;")
        lay.addWidget(hdr)

        def _row(button, style=None, height=26):
            button.setFixedHeight(height)
            button.setFont(QFont("Courier New", 7))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            if style:
                button.setStyleSheet(style)
            lay.addWidget(button)
            return button

        fs_btn = _row(QPushButton("⛶  TELA CHEIA  [F11]"), self._BTN_DIM)
        fs_btn.clicked.connect(self._toggle_fullscreen)

        self._brief_btn = _row(QPushButton())
        self._brief_btn.clicked.connect(self._toggle_brief)

        self._wake_btn = _row(QPushButton())
        self._wake_btn.clicked.connect(self._toggle_wake_word)
        self._wake_btn.setToolTip(
            "Em espera, escuta localmente por ‘Jarvis’, ‘Mark LXI’ ou ‘Hey Jarvis’. "
            "O áudio de espera não é enviado ao serviço de conversa."
        )
        self._wake_sleep_btn = _row(QPushButton())
        self._wake_sleep_btn.clicked.connect(self._tap_wake_manual)
        # Neutral until the real state lands from the background warm-up.
        self._wake_btn.setText("PALAVRA DE ATIVAÇÃO")
        self._wake_btn.setStyleSheet(self._BTN_DIM)
        self._wake_sleep_btn.hide()

        self._ptt_btn = _row(QPushButton())
        self._ptt_btn.clicked.connect(self._toggle_ptt)
        self._refresh_talk_btns()

        self._hud_btn = _row(QPushButton())
        self._hud_btn.clicked.connect(self._toggle_hud_style)
        self._refresh_hud_btn()

        w.adjustSize()
        return w

    def _warm_wake_state(self) -> None:
        """Work out the wake-word state off the UI thread, once.

        It used to be resolved when the drawer opened, and that made opening the
        drawer take two seconds the first time — measured at 2.10s, all of it
        `import openwakeword` dragging in onnxruntime behind it. The button
        count had nothing to do with it; the Qt thread was simply waiting on an
        import. Afterwards the same check costs about a millisecond, so it only
        ever needed to happen somewhere other than in front of the user.
        """
        def work():
            try:
                self._wake_state()
            except Exception:
                pass
            self._wake_btns_sig.emit()
        threading.Thread(target=work, daemon=True, name="wake-state-warm").start()

    def _toggle_drawer(self, checked: bool):
        if checked:
            self._close_controls()
            self._position_quick_drawer()
            self._quick_drawer.show()
            self._quick_drawer.raise_()
        else:
            self._quick_drawer.hide()

    def _toggle_controls(self, checked: bool):
        if checked:
            self._close_setup()
            self._refresh_wake_btns()   # cheap now: the state was warmed at boot
            self._position_ctrl_drawer()
            self._ctrl_drawer.show()
            self._ctrl_drawer.raise_()
        else:
            self._ctrl_drawer.hide()

    def _close_setup(self):
        if hasattr(self, "_quick_drawer"):
            self._quick_drawer.hide()
        if hasattr(self, "_drawer_btn"):
            self._drawer_btn.setChecked(False)

    def _close_controls(self):
        if hasattr(self, "_ctrl_drawer"):
            self._ctrl_drawer.hide()
        if hasattr(self, "_ctrl_btn"):
            self._ctrl_btn.setChecked(False)

    def _place_drawer(self, drawer, left: int):
        _W = 220
        drawer.setFixedWidth(_W)
        drawer.adjustSize()
        drawer.setGeometry(left, 54, _W, drawer.sizeHint().height())

    def _position_quick_drawer(self):
        if hasattr(self, "_quick_drawer"):
            self._place_drawer(self._quick_drawer, 12)

    def _position_ctrl_drawer(self):
        # Under its own header button rather than under the other one's.
        if hasattr(self, "_ctrl_drawer"):
            left = 12
            try:
                left = max(12, self._ctrl_btn.mapTo(self.centralWidget(),
                                                    QPoint(0, 0)).x() - 8)
            except Exception:
                pass
            self._place_drawer(self._ctrl_drawer, left)

    def _build_input_row(self) -> QHBoxLayout:
        row = QHBoxLayout(); row.setSpacing(5)
        self._input = QLineEdit()
        self._input.setPlaceholderText("Digite um comando ou uma pergunta…")
        self._input.setFont(QFont("Courier New", 9))
        self._input.setFixedHeight(30)
        self._input.setStyleSheet(f"""
            QLineEdit {{
            background: {C.DARK}; color: {C.WHITE};
                border: 1px solid {C.BORDER}; border-radius: 3px; padding: 3px 7px;
            }}
            QLineEdit:focus {{ border: 1px solid {C.PRI}; }}
        """)
        self._input.returnPressed.connect(self._send)
        row.addWidget(self._input)

        send = QPushButton("▸")
        send.setFixedSize(30, 30)
        send.setFont(QFont("Courier New", 11, QFont.Weight.Bold))
        send.setCursor(Qt.CursorShape.PointingHandCursor)
        send.setStyleSheet(f"""
            QPushButton {{
                background: {C.PANEL}; color: {C.PRI};
                border: 1px solid {C.PRI_DIM}; border-radius: 3px;
            }}
            QPushButton:hover {{ background: {C.PRI_GHO}; border: 1px solid {C.PRI}; }}
        """)
        send.clicked.connect(self._send)
        row.addWidget(send)
        return row

    def _build_content_panel(self) -> QWidget:
        """
        Collapsible panel below the HUD — shows search results, news, briefings.
        Hidden by default; appears when show_content() is called.
        """
        w = QWidget()
        w.setObjectName("ContentPanel")
        w.setStyleSheet(f"""
            QWidget#ContentPanel {{
                background: {C.PANEL};
                border-top: 1px solid {C.BORDER_B};
            }}
        """)
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 7, 12, 8)
        lay.setSpacing(5)

        # ── header row ───────────────────────────────────────────────────────
        hdr = QHBoxLayout(); hdr.setSpacing(6)

        dot = QLabel("◈")
        dot.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        dot.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(dot)

        self._content_title_lbl = QLabel("RESUMO")
        self._content_title_lbl.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._content_title_lbl.setStyleSheet(
            f"color: {C.PRI}; background: transparent; letter-spacing: 1px;"
        )
        hdr.addWidget(self._content_title_lbl)
        hdr.addStretch()

        self._content_ts_lbl = QLabel("")
        self._content_ts_lbl.setFont(QFont("Courier New", 7))
        self._content_ts_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        hdr.addWidget(self._content_ts_lbl)

        dismiss = QPushButton("FECHAR  ✕")
        dismiss.setFont(QFont("Courier New", 7))
        dismiss.setFixedHeight(18)
        dismiss.setCursor(Qt.CursorShape.PointingHandCursor)
        dismiss.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 2px; padding: 0 5px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        dismiss.clicked.connect(w.hide)
        hdr.addWidget(dismiss)
        lay.addLayout(hdr)

        # ── separator ─────────────────────────────────────────────────────────
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet(f"color: {C.BORDER};"); lay.addWidget(sep)

        # ── text display ──────────────────────────────────────────────────────
        self._content_display = QTextEdit()
        self._content_display.setReadOnly(True)
        self._content_display.setFont(QFont("Courier New", 8))
        self._content_display.setMinimumHeight(60)
        self._content_display.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self._content_display.setStyleSheet(f"""
            QTextEdit {{
                background: {C.DARK};
                color: {C.TEXT};
                border: 1px solid {C.BORDER};
                border-radius: 3px;
                padding: 6px 8px;
                selection-background-color: {C.PRI_GHO};
            }}
            QScrollBar:vertical {{
                background: {C.BG}; width: 6px; border: none;
            }}
            QScrollBar::handle:vertical {{
                background: {C.BORDER_B}; border-radius: 3px; min-height: 16px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0; border: none;
            }}
        """)
        lay.addWidget(self._content_display)

        return w

    def _show_content(self, title: str, text: str):
        """Slot — runs on Qt main thread. Updates and shows the content panel."""
        import time as _time
        # The panel opens below the head, so the head looks down at it. It is a
        # tiny thing that answers "did that land?" before you read a word.
        self.hud.glance(0.0, -0.85, hold=1.3)
        self._content_title_lbl.setText(title.upper()[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        self._content_display.setPlainText(text)
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start
        )
        first_show = not self._content_panel.isVisible()
        self._content_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 220, 120), 220])

    # ── document review ──────────────────────────────────────────────────────
    # Rendered as rich text into the content panel that already exists, rather
    # than into a panel of its own. A review is read, not clicked, so QTextEdit
    # gives scrolling, selection and copy for nothing, and the HUD gains no
    # widget it has to lay out. Severity decides colour and order here because
    # that is presentation; the plugin supplies no styling and knows no palette,
    # which is also what lets a re-theme repaint a review correctly.

    # Severity is marked by a symbol and a colour, not by a word. The findings
    # themselves are in the user's language, and "[SERIOUS]" sitting inside a
    # Turkish sentence is the kind of seam this project tries not to have —
    # while translating the tag would mean a table per language, which is worse.
    # A shape carries it in every language, and shape plus colour still reads
    # for someone who cannot separate red from amber. What the marks mean
    # arrives the way everything else does: JARVIS says it out loud.
    _REVIEW_MARKS = {"serious": ("RED", "▲"), "caution": ("ACC2", "●"), "note": ("PRI_DIM", "·")}

    @staticmethod
    def _esc(s) -> str:
        return (str(s or "").replace("&", "&amp;").replace("<", "&lt;")
                .replace(">", "&gt;").replace("\n", "<br>"))

    def _show_review(self, title: str, summary: str, findings, unclear):
        """Slot — Qt main thread. Lays a document review into the content panel."""
        e = self._esc
        parts = [f'<div style="color:{C.TEXT}; font-family:Courier New;">']

        if summary:
            parts.append(
                f'<div style="color:{C.WHITE}; border-left:2px solid {C.PRI};'
                f' padding-left:8px; margin-bottom:10px;">{e(summary)}</div>')

        for f in (findings or []):
            key, mark = self._REVIEW_MARKS.get(f.get("severity"), ("PRI_DIM", "·"))
            colour = getattr(C, key)
            parts.append(f'<div style="margin-bottom:11px;">')
            parts.append(
                f'<span style="color:{colour}; font-weight:bold;">{mark}</span> '
                f'<span style="color:{C.WHITE}; font-weight:bold;">'
                f'{e(f.get("heading"))}</span>')
            if f.get("detail"):
                parts.append(f'<div style="margin-left:12px;">{e(f["detail"])}</div>')
            if f.get("quote"):
                # The document's own wording, visually separated from the
                # explanation so the two are never mistaken for each other.
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_DIM};'
                    f' border-left:1px solid {C.BORDER}; padding-left:7px;">'
                    f'&ldquo;{e(f["quote"])}&rdquo;</div>')
            if f.get("suggestion"):
                parts.append(
                    f'<div style="margin-left:12px; color:{C.PRI};">'
                    f'&rarr; {e(f["suggestion"])}</div>')
            parts.append('</div>')

        if unclear:
            parts.append(
                f'<div style="margin-top:6px; border-top:1px solid {C.BORDER};'
                f' padding-top:7px; color:{C.TEXT_MED};">'
                'The document does not settle:</div>')
            for u in unclear:
                parts.append(
                    f'<div style="margin-left:12px; color:{C.TEXT_MED};">'
                    f'&middot; {e(u)}</div>')
        parts.append('</div>')

        import time as _time
        self.hud.glance(0.0, -0.85, hold=1.3)
        # Left as written, not upper-cased. The other content-panel titles are
        # the app's own English labels, but this one is the document's name in
        # the user's language, and str.upper() applies English casing rules to
        # it: Turkish "Sözleşmesi" comes back "SÖZLEŞMESI", having lost the
        # dotted capital İ. Python has no locale-aware upper to reach for, and
        # imposing one language's rules on all of them is the bug, not the fix.
        self._content_title_lbl.setText((title or "Documento")[:48])
        self._content_ts_lbl.setText(_time.strftime("%H:%M:%S"))
        self._content_display.setHtml("".join(parts))
        self._content_display.moveCursor(
            self._content_display.textCursor().MoveOperation.Start)
        first_show = not self._content_panel.isVisible()
        self._content_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 260, 120), 260, 0])

    # ── quiz panel ───────────────────────────────────────────────────────────
    # An interactive twin of the content panel. The plugin only ever hands over
    # questions; everything about asking, marking and reporting happens here,
    # and the finished result is pushed back into the conversation the same way
    # a dropped file is — as a message JARVIS reads and responds to. That keeps
    # the tool call short (it returns the moment the board is up) and leaves the
    # talking to the assistant, in the user's own language.

    def _quiz_btn(self, text: str, primary: bool = False) -> QPushButton:
        b = QPushButton(text)
        b.setFont(QFont("Courier New", 8))
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setMinimumHeight(24)
        edge = C.BORDER_B if primary else C.BORDER
        col = C.PRI if primary else C.TEXT_MED
        b.setStyleSheet(f"""
            QPushButton {{
                background: {C.PANEL2}; color: {col};
                border: 1px solid {edge}; border-radius: 2px;
                padding: 3px 9px; text-align: left;
            }}
            QPushButton:hover {{ color: {C.WHITE}; border-color: {C.PRI_DIM}; }}
            QPushButton:disabled {{ color: {C.TEXT_DIM}; border-color: {C.BORDER}; }}
        """)
        return b

    def _build_quiz_panel(self) -> QWidget:
        w = QWidget()
        w.setObjectName("QuizPanel")
        w.setStyleSheet(f"""
            QWidget#QuizPanel {{
                background: {C.PANEL};
                border-top: 1px solid {C.BORDER_B};
            }}
        """)
        w.hide()

        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 7, 12, 8)
        lay.setSpacing(6)

        hdr = QHBoxLayout(); hdr.setSpacing(6)
        dot = QLabel("◈")
        dot.setFont(QFont("Courier New", 9, QFont.Weight.Bold))
        dot.setStyleSheet(f"color: {C.PRI}; background: transparent;")
        hdr.addWidget(dot)

        self._quiz_title_lbl = QLabel("QUESTIONÁRIO")
        self._quiz_title_lbl.setFont(QFont("Courier New", 8, QFont.Weight.Bold))
        self._quiz_title_lbl.setStyleSheet(
            f"color: {C.PRI}; background: transparent; letter-spacing: 1px;")
        hdr.addWidget(self._quiz_title_lbl)
        hdr.addStretch()

        self._quiz_count_lbl = QLabel("")
        self._quiz_count_lbl.setFont(QFont("Courier New", 7))
        self._quiz_count_lbl.setStyleSheet(f"color: {C.TEXT_DIM}; background: transparent;")
        hdr.addWidget(self._quiz_count_lbl)

        quit_btn = QPushButton("FECHAR  ✕")
        quit_btn.setFont(QFont("Courier New", 7))
        quit_btn.setFixedHeight(18)
        quit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        quit_btn.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 2px; padding: 0 5px;
            }}
            QPushButton:hover {{ color: {C.TEXT}; border-color: {C.BORDER_B}; }}
        """)
        quit_btn.clicked.connect(self._hide_quiz)
        hdr.addWidget(quit_btn)
        lay.addLayout(hdr)

        rule = QFrame(); rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {C.BORDER};")
        lay.addWidget(rule)

        self._quiz_q_lbl = QLabel("")
        self._quiz_q_lbl.setWordWrap(True)
        self._quiz_q_lbl.setFont(QFont("Courier New", 9))
        self._quiz_q_lbl.setStyleSheet(f"color: {C.WHITE}; background: transparent;")
        lay.addWidget(self._quiz_q_lbl)

        self._quiz_answers = QWidget()
        self._quiz_answers.setStyleSheet("background: transparent;")
        self._quiz_answers_lay = QVBoxLayout(self._quiz_answers)
        self._quiz_answers_lay.setContentsMargins(0, 2, 0, 0)
        self._quiz_answers_lay.setSpacing(4)
        lay.addWidget(self._quiz_answers)

        self._quiz_note_lbl = QLabel("")
        self._quiz_note_lbl.setWordWrap(True)
        self._quiz_note_lbl.setFont(QFont("Courier New", 8))
        self._quiz_note_lbl.setStyleSheet(f"color: {C.TEXT_MED}; background: transparent;")
        self._quiz_note_lbl.hide()
        lay.addWidget(self._quiz_note_lbl)

        foot = QHBoxLayout()
        foot.addStretch()
        self._quiz_next_btn = self._quiz_btn("NEXT  →", primary=True)
        self._quiz_next_btn.setFixedWidth(110)
        self._quiz_next_btn.clicked.connect(self._quiz_next)
        self._quiz_next_btn.hide()
        foot.addWidget(self._quiz_next_btn)
        lay.addLayout(foot)

        self._quiz = None
        return w

    def _show_quiz(self, topic: str, questions, grader=None):
        """Slot — Qt main thread. Puts a fresh quiz on the board."""
        if not questions:
            return
        self._quiz = {
            "topic": topic or "",
            "questions": list(questions),
            "grader": grader,
            "i": 0,
            "results": [],
            "answered": False,
        }
        self._quiz_title_lbl.setText((topic or "QUESTIONÁRIO").upper()[:48])
        self.hud.glance(0.0, -0.85, hold=1.3)
        first_show = not self._quiz_panel.isVisible()
        self._quiz_panel.show()
        if first_show:
            total = self._center_split.height()
            self._center_split.setSizes([max(total - 250, 120), 0, 250])
        self._quiz_render()

    def _hide_quiz(self):
        self._quiz = None
        self._quiz_panel.hide()

    def _quiz_clear_answers(self):
        while self._quiz_answers_lay.count():
            item = self._quiz_answers_lay.takeAt(0)
            child = item.widget()
            if child is not None:
                child.setParent(None)
                child.deleteLater()

    def _quiz_render(self):
        q = self._quiz["questions"][self._quiz["i"]]
        n, total = self._quiz["i"] + 1, len(self._quiz["questions"])
        self._quiz_count_lbl.setText(f"{n} / {total}")
        self._quiz_q_lbl.setText(q.get("question", ""))
        self._quiz_note_lbl.hide()
        self._quiz_next_btn.hide()
        self._quiz["answered"] = False
        self._quiz_clear_answers()

        opts = q.get("options") or []
        if opts:
            for text in opts:
                b = self._quiz_btn("   " + text)
                b.clicked.connect(lambda _=False, t=text: self._quiz_submit(t))
                self._quiz_answers_lay.addWidget(b)
        else:
            row = QWidget(); row.setStyleSheet("background: transparent;")
            h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
            field = QLineEdit()
            field.setFont(QFont("Courier New", 9))
            field.setPlaceholderText("sua resposta")
            field.setStyleSheet(f"""
                QLineEdit {{
                    background: {C.PANEL2}; color: {C.WHITE};
                    border: 1px solid {C.BORDER}; border-radius: 2px; padding: 4px 7px;
                }}
                QLineEdit:focus {{ border-color: {C.PRI_DIM}; }}
            """)
            send = self._quiz_btn("ANSWER", primary=True)
            send.setFixedWidth(90)
            field.returnPressed.connect(lambda: self._quiz_submit(field.text()))
            send.clicked.connect(lambda: self._quiz_submit(field.text()))
            h.addWidget(field, stretch=1)
            h.addWidget(send)
            self._quiz_answers_lay.addWidget(row)
            field.setFocus()

    def _quiz_submit(self, given: str):
        if self._quiz is None or self._quiz["answered"]:
            return
        self._quiz["answered"] = True
        q = self._quiz["questions"][self._quiz["i"]]
        grader = self._quiz.get("grader")
        verdict = None
        if callable(grader):
            try:
                verdict = grader(q, given)
            except Exception:
                verdict = None
        self._quiz["results"].append({
            "question": q.get("question", ""),
            "type": q.get("type", ""),
            "given": str(given or "").strip(),
            "answer": q.get("answer", ""),
            "correct": verdict,
        })

        for i in range(self._quiz_answers_lay.count()):
            wdg = self._quiz_answers_lay.itemAt(i).widget()
            if wdg is not None:
                wdg.setEnabled(False)

        if verdict is True:
            mark, colour = "✓  correct", C.GREEN
        elif verdict is False:
            mark, colour = "✕  " + str(q.get("answer", "")), C.RED
        else:
            # Open answers and near-miss gap-fills are JARVIS's to judge. Saying
            # so is honest; marking it wrong here would be a guess.
            mark, colour = "…  noted — I'll go over this one with you", C.ACC2
        note = q.get("note") or ""
        self._quiz_note_lbl.setText(mark + (("\n" + note) if note else ""))
        self._quiz_note_lbl.setStyleSheet(f"color: {colour}; background: transparent;")
        self._quiz_note_lbl.show()

        last = self._quiz["i"] >= len(self._quiz["questions"]) - 1
        self._quiz_next_btn.setText("CONCLUIR  →" if last else "PRÓXIMA  →")
        self._quiz_next_btn.show()
        self._quiz_next_btn.setFocus()

    def _quiz_next(self):
        if self._quiz is None:
            return
        if self._quiz["i"] >= len(self._quiz["questions"]) - 1:
            self._quiz_finish()
        else:
            self._quiz["i"] += 1
            self._quiz_render()

    def _quiz_finish(self):
        if self._quiz is None:
            return
        topic = self._quiz["topic"]
        results = self._quiz["results"]
        right = sum(1 for r in results if r["correct"] is True)
        unsure = sum(1 for r in results if r["correct"] is None)
        total = len(results)
        self._quiz_panel.hide()
        self._quiz = None

        self._log.append_log(f"QUESTIONÁRIO: {topic or 'quiz'} — {right}/{total} correct")

        # Hand it back to JARVIS as a message, not as a tool return: the tool
        # call ended minutes ago. This is the same channel a dropped file uses.
        lines = [f"[QUIZ_DONE] topic={topic or 'general'} | "
                 f"auto-marked {right}/{total} correct"
                 + (f", {unsure} still need your marking" if unsure else "")]
        for i, r in enumerate(results, 1):
            state = ("correct" if r["correct"] is True
                     else "wrong" if r["correct"] is False else "NEEDS MARKING")
            lines.append(
                f"{i}. [{r['type']}] {r['question']} | they answered: "
                f"{r['given'] or '(blank)'} | expected: {r['answer']} | {state}")
        lines.append(
            "Mark every question flagged NEEDS MARKING yourself — accept an answer "
            "that means the same thing. Then tell them how they did in their own "
            "language: the score, what they got wrong and why, in a couple of "
            "sentences. Offer another round only if it fits. "
            "Remember something only if it would still matter next week — that they "
            "are working through a subject, or keep missing the same thing. A score "
            "from one session is not worth a memory, and a memory per quiz would "
            "bury the things that are.")
        msg = "\n".join(lines)
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def _build_footer(self) -> QWidget:
        w = QWidget()
        w.setFixedHeight(22)
        w.setStyleSheet(f"background: {C.DARK}; border-top: 1px solid {C.BORDER};")
        lay = QHBoxLayout(w); lay.setContentsMargins(14, 0, 14, 0)

        def _fl(txt, color=C.TEXT_MED):
            l = QLabel(txt); l.setFont(QFont("Courier New", 7))
            l.setStyleSheet(f"color: {color}; background: transparent;")
            return l

        lay.addWidget(_fl("[F4] Mute  ·  [F11] Fullscreen"))
        lay.addStretch()
        lay.addWidget(_fl(f"By {APP_AUTHOR}", C.PRI_DIM))
        return w

    def _on_file_selected(self, path: str):
        self._current_file = path
        p    = Path(path)
        cat  = _file_category(p)
        icon = _FILE_ICONS.get(cat, _FILE_ICONS["unknown"])
        size = _fmt_size(p.stat().st_size)
        self._file_hint.setText(f"{icon}  {p.name}  ·  {size}  ·  Diga ao {self._assistant_name} o que fazer com o arquivo")
        self._log.append_log(f"FILE: {p.name} ({size}) loaded")
        if self.on_text_command:
            msg = (
                f"[FILE_UPLOADED] path={path} | name={p.name} | "
                f"type={p.suffix.lstrip('.')} | size={size} | "
                f"Briefly tell the user you can see the file '{p.name}' "
                f"({size}) has been uploaded and ask what they'd like to do with it."
            )
            threading.Thread(target=self.on_text_command, args=(msg,), daemon=True).start()

    def notify_phone_connected(self) -> None:
        if self._remote_overlay and self._remote_overlay.isVisible():
            self._remote_overlay.mark_connected()

    def _open_remote(self):
        if not self.on_remote_clicked:
            self._log.append_log("SYS: Dashboard not running — remote unavailable.")
            return
        result = self.on_remote_clicked()
        if not result:
            self._log.append_log("SYS: Could not generate remote key.")
            return
        url    = result[0]
        key    = result[1]
        auto   = result[2] if len(result) >= 3 else ""
        manual = result[3] if len(result) >= 4 else url
        if self._remote_overlay:
            self._remote_overlay._do_close()
        cw  = self.centralWidget()
        ow, oh = RemoteKeyOverlay._OW, RemoteKeyOverlay._OH
        ov  = RemoteKeyOverlay(url, key, auto_login_url=auto, manual_url=manual,
                               expiry_secs=600, parent=cw)
        ov.set_new_key_callback(self.on_remote_clicked)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.closed.connect(lambda: setattr(self, '_remote_overlay', None))
        ov.show()
        self._remote_overlay = ov
        self._log.append_log(f"SYS: Remote key generated — manual: {manual or url}")

    # ── Auto-start ──────────────────────────────────────────────────────────────

    @staticmethod
    def _autostart_state_file() -> Path:
        return CONFIG_DIR / "autostart_state.json"

    def _autostart_was_configured(self) -> bool:
        try:
            state = json.loads(self._autostart_state_file().read_text(encoding="utf-8"))
            return state.get("configured") is True
        except Exception:
            return False

    def _save_autostart_configured(self) -> None:
        path = self._autostart_state_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(json.dumps({"configured": True}, indent=2), encoding="utf-8")
        os.replace(temp, path)

    def _ensure_default_autostart(self) -> None:
        """Enable login startup once; keep a later user choice across launches."""
        if self._autostart_was_configured():
            return
        try:
            if not self._check_autostart():
                self._set_autostart(True)
                self._log.append_log("SYS: J.A.R.V.I.S. iniciará junto com o sistema. Você pode desativar isso nas configurações.")
            self._save_autostart_configured()
        except Exception as e:
            self._log.append_log(f"ERR: Não foi possível configurar a inicialização automática — {e}")

    def _check_autostart(self) -> bool:
        """Returns True if auto-start is currently registered on this OS."""
        try:
            if _OS == "Windows":
                import winreg
                key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                    r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ)
                try:
                    winreg.QueryValueEx(key, "JARVIS_AI")
                    return True
                except FileNotFoundError:
                    return False
                finally:
                    winreg.CloseKey(key)
            elif _OS == "Darwin":
                return (Path.home() / "Library" / "LaunchAgents"
                        / "com.jarvis.assistant.plist").exists()
            else:
                return (Path.home() / ".config" / "autostart" / "jarvis.desktop").exists()
        except Exception:
            return False

    def _toggle_autostart(self):
        currently_on = self._check_autostart()
        try:
            enabled = not currently_on
            self._set_autostart(enabled)
            self._save_autostart_configured()
            self._update_autostart_btn(enabled)
            self._log.append_log(
                f"SYS: Auto-start {'enabled' if enabled else 'disabled'}.")
        except Exception as e:
            self._log.append_log(f"ERR: Auto-start failed — {e}")

    def _set_autostart(self, enabled: bool) -> None:
        """Register or remove this app from the current user's login startup."""
        script = str(Path(__file__).resolve().parent / "main.py")
        if getattr(sys, "frozen", False):
            command = [str(Path(sys.executable).resolve())]
        else:
            exe = Path(sys.executable).resolve()
            if _OS == "Windows":
                pythonw = exe.parent / "pythonw.exe"
                exe = pythonw if pythonw.exists() else exe
            command = [str(exe), script]

        if _OS == "Windows":
            import winreg
            reg = winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                winreg.KEY_ALL_ACCESS,
            )
            try:
                if enabled:
                    winreg.SetValueEx(reg, "JARVIS_AI", 0, winreg.REG_SZ,
                                      subprocess.list2cmdline(command))
                else:
                    try:
                        winreg.DeleteValue(reg, "JARVIS_AI")
                    except FileNotFoundError:
                        pass
            finally:
                winreg.CloseKey(reg)
        elif _OS == "Darwin":
            import plistlib
            plist_dir = Path.home() / "Library" / "LaunchAgents"
            plist_dir.mkdir(parents=True, exist_ok=True)
            plist = plist_dir / "com.jarvis.assistant.plist"
            if enabled:
                payload = plistlib.dumps({
                    "Label": "com.jarvis.assistant",
                    "ProgramArguments": command,
                    "RunAtLoad": True,
                }, fmt=plistlib.FMT_XML)
                temp = plist.with_suffix(".plist.tmp")
                temp.write_bytes(payload)
                os.replace(temp, plist)
            else:
                plist.unlink(missing_ok=True)
        else:
            desk_dir = Path.home() / ".config" / "autostart"
            desk_dir.mkdir(parents=True, exist_ok=True)
            desk = desk_dir / "jarvis.desktop"
            if enabled:
                def quote_exec_arg(value: str) -> str:
                    value = (value.replace("%", "%%").replace("\\", "\\\\")
                             .replace('"', '\\"').replace("`", "\\`")
                             .replace("$", "\\$"))
                    return f'"{value}"'
                exec_line = " ".join(quote_exec_arg(arg) for arg in command)
                desk.write_text(
                    "[Desktop Entry]\n"
                    f"Name={self._assistant_name}\n"
                    f"Exec={exec_line}\n"
                    "Type=Application\nTerminal=false\n"
                    "X-GNOME-Autostart-enabled=true\n",
                    encoding="utf-8",
                )
            else:
                desk.unlink(missing_ok=True)

    def _update_autostart_btn(self, enabled: bool):
        if not hasattr(self, '_autostart_btn'):
            return
        if enabled:
            self._autostart_btn.setText("◉  INICIAR COM O SISTEMA: ATIVADO")
            self._autostart_btn.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PRI_GHO}; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 3px;
                }}
                QPushButton:hover {{ background: {C.PANEL2}; }}
            """)
        else:
            self._autostart_btn.setText("◉  INICIAR COM O SISTEMA: DESATIVADO")
            self._autostart_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                }}
                QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
            """)

    def _toggle_brief(self):
        from memory.config_manager import get_brief_enabled, save_brief_enabled
        new_val = not get_brief_enabled()
        save_brief_enabled(new_val)
        self._update_brief_btn(new_val)

    # ── Wake word settings ───────────────────────────────────────────────────

    def _wake_state(self) -> dict:
        """Combined state for the two wake-word buttons. Readiness is a cheap,
        deterministic on-disk check now (see core.wake_word.is_ready), so there
        is nothing to cache — the button never flickers to a stale value."""
        if self.wake_get_state:
            try:
                s = self.wake_get_state()
                return {"ready": bool(s.get("ready")),
                        "enabled": bool(s.get("enabled")),
                        "awake": bool(s.get("awake"))}
            except Exception:
                pass
        # Before JarvisLive has wired its callback (drawer built at startup).
        ready, enabled = False, False
        try:
            from core.wake_word import is_ready
            from memory.config_manager import get_wake_word_enabled
            ready, enabled = is_ready(), get_wake_word_enabled()
        except Exception:
            pass
        return {"ready": ready, "enabled": enabled, "awake": True}

    def _refresh_wake_btns(self):
        if not hasattr(self, '_wake_btn'):
            return
        st = self._wake_state()
        _on = f"""
            QPushButton {{ background: {C.PRI_GHO}; color: {C.GREEN};
                border: 1px solid {C.GREEN_D}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ background: {C.PANEL2}; }}"""
        _off = f"""
            QPushButton {{ background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}"""
        self._wake_btn.setEnabled(True)
        if not st["ready"]:
            self._wake_btn.setText("CONFIGURAR GATILHOS DE VOZ")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()
        elif st["enabled"]:
            self._wake_btn.setText("GATILHOS DE VOZ: ATIVADOS")
            self._wake_btn.setStyleSheet(_on)
            self._wake_sleep_btn.show()
            self._wake_sleep_btn.setText("DORMIR AGORA" if st["awake"] else "ATIVAR AGORA")
            self._wake_sleep_btn.setStyleSheet(_off)
        else:
            self._wake_btn.setText("GATILHOS DE VOZ: DESATIVADOS")
            self._wake_btn.setStyleSheet(_off)
            self._wake_sleep_btn.hide()

    def _refresh_talk_btns(self):
        """Repaint the push-to-talk row from the saved setting."""
        if not hasattr(self, "_ptt_btn"):
            return
        from core.hotkey import chord_label
        from memory.config_manager import get_push_to_talk_enabled
        _on = f"""
            QPushButton {{ background: {C.PRI_GHO}; color: {C.GREEN};
                border: 1px solid {C.GREEN_D}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ background: {C.PANEL2}; }}"""
        _off = f"""
            QPushButton {{ background: transparent; color: {C.TEXT_DIM};
                border: 1px solid {C.BORDER}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}"""

        ptt = get_push_to_talk_enabled()
        self._ptt_btn.setText(f"APERTAR PARA FALAR: {chord_label()}" if ptt
                              else "APERTAR PARA FALAR: DESATIVADO")
        self._ptt_btn.setStyleSheet(_on if ptt else _off)
        self._ptt_btn.setToolTip(
            "Microphone stays closed until you hold the key — nothing is sent "
            "while you are not holding it." if ptt
            else "Hold a key to talk instead of streaming the mic continuously.")


    def _refresh_hud_btn(self):
        from memory.config_manager import get_hud_style
        current = get_hud_style()
        # Neither state is "off", so both read as active — this is a choice
        # between two things, not a switch with a disabled side.
        style = f"""
            QPushButton {{ background: {C.PANEL2}; color: {C.PRI};
                border: 1px solid {C.BORDER_A}; border-radius: 3px;
                text-align: left; padding: 0 8px; }}
            QPushButton:hover {{ color: {C.WHITE}; border: 1px solid {C.BORDER_B}; }}"""
        labels = {
            "particles": "●  ESFERA PARTÍCULAS",
            "globe": "◉  HOLOGRAMA 3D",
            "face": "ROSTO ANIMADO",
            "core": "◈  NÚCLEO REATOR",
        }
        self._hud_btn.setText(labels.get(current, labels["particles"]))
        self._hud_btn.setStyleSheet(style)
        self._hud_btn.setToolTip(
            "Centro do painel. Clique para alternar entre esfera de partículas "
            "(visual do jarvis-main), holograma 3D, rosto animado e núcleo reator.")

    def _toggle_hud_style(self):
        """Swap the centrepiece. Both objects stay in memory, so the change is
        instant and switching back costs nothing."""
        from memory.config_manager import get_hud_style, save_hud_style
        order = ("particles", "globe", "face", "core")
        current = get_hud_style()
        try:
            idx = order.index(current)
        except ValueError:
            idx = 0
        want = order[(idx + 1) % len(order)]
        save_hud_style(want)
        try:
            self.hud.hud_style = want
            self.hud.update()
        except Exception:
            pass
        self._refresh_hud_btn()
        labels = {
            "particles": "esfera de partículas",
            "globe": "esfera holográfica",
            "face": "rosto animado",
            "core": "núcleo reator",
        }
        self._log.append_log(f"SYS: Painel alterado para {labels.get(want, want)}.")

    def _toggle_ptt(self):
        from memory.config_manager import (get_push_to_talk_enabled,
                                           save_push_to_talk_enabled)
        want = not get_push_to_talk_enabled()
        save_push_to_talk_enabled(want)
        scope = None
        if self.on_push_to_talk:
            try:
                scope = self.on_push_to_talk(want)
            except Exception as e:
                self._log.append_log(f"ERR: Push-to-talk failed — {e}")
                save_push_to_talk_enabled(False)
                want = False
        self._apply_ptt_shortcut(want and scope != "global")
        self._refresh_talk_btns()

    def _apply_ptt_shortcut(self, needed: bool):
        """Bind the chord inside the window when no global hook is available.

        On macOS and Linux there is no dependency-free way to read global key
        state, so the chord is at least live whenever this window has focus.
        Qt gives no key-release for a QShortcut, so a press latches the mic open
        and a short timer closes it; held down, auto-repeat keeps pushing that
        timer out, which behaves like holding a key.
        """
        from PyQt6.QtGui import QKeySequence, QShortcut
        from core.hotkey import qt_sequence

        if not needed:
            sc = getattr(self, "_ptt_sc", None)
            if sc is not None:
                sc.setEnabled(False)
                self._ptt_sc = None
            self._ptt_hold(False)
            return
        if getattr(self, "_ptt_sc", None) is not None:
            return

        self._ptt_release = QTimer(self)
        self._ptt_release.setSingleShot(True)
        self._ptt_release.setInterval(420)
        self._ptt_release.timeout.connect(lambda: self._ptt_hold(False))

        def _press():
            self._ptt_hold(True)
            self._ptt_release.start()

        self._ptt_sc = QShortcut(QKeySequence(qt_sequence()), self)
        self._ptt_sc.setAutoRepeat(True)
        self._ptt_sc.activated.connect(_press)

    def _ptt_hold(self, held: bool):
        """Report a windowed press/release to whoever owns the microphone."""
        cb = getattr(self, "ptt_hold", None)
        if cb:
            try:
                cb(bool(held))
            except Exception:
                pass

    def _toggle_wake_word(self):
        st = self._wake_state()
        if not st["ready"]:
            # First time: download openwakeword + model in a worker thread.
            self._wake_btn.setText("BAIXANDO MODELOS… (uma vez)")
            self._wake_btn.setEnabled(False)
            def _work():
                try:
                    from core.wake_word import install_and_download
                    ok, msg = install_and_download(
                        logger=lambda m: self._log_sig.emit(f"SYS: {m}"))
                except Exception as e:
                    ok, msg = False, str(e)
                self._wake_dl_sig.emit(ok, msg)
            threading.Thread(target=_work, daemon=True).start()
            return
        # Already downloaded → just flip enabled/disabled through JarvisLive.
        if self.on_wake_toggle:
            try:
                result = self.on_wake_toggle(not st["enabled"])
                if result == "unavailable":
                    self._log.append_log("ERR: Os gatilhos de voz não iniciaram. Confira o microfone e tente novamente.")
            except Exception:
                pass
        self._refresh_wake_btns()

    def _on_wake_install_done(self, ok: bool, msg: str):
        if ok and self.on_wake_toggle:
            try:
                state = self.on_wake_toggle(True)
                if state == "unavailable":
                    ok = False
                    msg = "Os modelos foram instalados, mas o detector de voz não iniciou. Verifique a instalação de áudio e tente novamente."
            except Exception as e:
                ok, msg = False, str(e)
        self._log_sig.emit(
            f"SYS: {'Gatilhos locais prontos: Jarvis, Mark LXI e Hey Jarvis.' if ok else 'Falha ao configurar os gatilhos de voz: ' + msg}"
        )
        self._refresh_wake_btns()

    def _tap_wake_manual(self):
        if self.on_wake_manual:
            try:
                self.on_wake_manual()
            except Exception:
                pass
        self._refresh_wake_btns()

    def _update_brief_btn(self, enabled: bool):
        if not hasattr(self, '_brief_btn'):
            return
        if enabled:
            self._brief_btn.setText("☀  RESUMO MATINAL: ATIVADO")
            self._brief_btn.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PRI_GHO}; color: {C.GREEN};
                    border: 1px solid {C.GREEN_D}; border-radius: 3px;
                    text-align: left; padding: 0 8px;
                }}
                QPushButton:hover {{ background: {C.PANEL2}; }}
            """)
        else:
            self._brief_btn.setText("☀  RESUMO MATINAL: DESATIVADO")
            self._brief_btn.setStyleSheet(f"""
                QPushButton {{
                    background: transparent; color: {C.TEXT_DIM};
                    border: 1px solid {C.BORDER}; border-radius: 3px;
                    text-align: left; padding: 0 8px;
                }}
                QPushButton:hover {{ color: {C.TEXT}; border: 1px solid {C.BORDER_B}; }}
            """)

    # ── Customization ────────────────────────────────────────────────────────────

    def _open_customize(self):
        cfg = _read_full_config()
        if self._customize_overlay:
            self._customize_overlay.hide()
        cw = self.centralWidget()
        ov = CustomizeOverlay(
            cfg.get("assistant_name", "MARK LXI") or "J.A.R.V.I.S.",
            cfg.get("user_name", ""),
            current_palette().get("PRI", DEFAULT_UI_COLOR),
            cfg.get("voice_name", ""),
            parent=cw,
        )
        ow, oh = CustomizeOverlay._OW, CustomizeOverlay._OH
        oh = min(oh, cw.height() - 16)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.palette_requested.connect(self._open_palette_editor)
        ov.saved.connect(self._apply_name_update)
        ov.show()
        self._customize_overlay = ov

    def _open_palette_editor(self):
        """Open the full editor for all interface colours."""
        cw = self.centralWidget()
        if getattr(self, "_palette_editor_overlay", None):
            self._palette_editor_overlay.hide()
        editor = PaletteEditorOverlay(current_palette(), parent=cw, base_color=get_ui_base_color())
        width = min(PaletteEditorOverlay._OW, max(560, cw.width() - 24))
        height = min(PaletteEditorOverlay._OH, max(420, cw.height() - 24))
        editor.setGeometry((cw.width() - width) // 2, (cw.height() - height) // 2, width, height)
        editor.on_preview = self._preview_ui_palette
        editor.saved.connect(self._save_ui_palette)
        editor.show()
        editor.raise_()
        self._palette_editor_overlay = editor

    def _preview_ui_palette(self, palette: dict[str, str], base_color: str | None = None):
        """Apply a live preview without saving it yet."""
        old = current_palette()
        if apply_ui_palette(palette):
            if base_color and _valid_hex_color(base_color):
                set_ui_base_color(base_color)
            retheme_all_widgets(old, current_palette())

    def _save_ui_palette(self, palette: dict[str, str], base_color: str | None = None):
        """Persist the complete palette and its master colour for the next session."""
        try:
            old = current_palette()
            if not apply_ui_palette(palette):
                raise ValueError("Paleta de cores inválida")
            if base_color and not set_ui_base_color(base_color):
                raise ValueError("Cor principal inválida")
            new = current_palette()
            retheme_all_widgets(old, new)
            save_ui_palette(new, base_color=base_color or get_ui_base_color())
            self._log.append_log("SYS: Harmonized UI palette saved — next session will use these colours")
        except Exception as exc:
            self._log.append_log(f"ERR: UI palette save failed — {exc}")

    def _apply_name_update(self, name: str, user_name: str, ui_color: str = "",
                           voice: str = ""):
        """Update all name/theme-dependent UI elements and persist to config."""
        self._assistant_name = name.strip() or "J.A.R.V.I.S."
        display = self._assistant_name.upper()
        self.setWindowTitle(f"{display} — {APP_VERSION}")
        self._title_lbl.setText(display)
        if display in ("JARVIS", "J.A.R.V.I.S"):
            self._sub_lbl.setText("Um Sistema Bastante Inteligente")
        else:
            self._sub_lbl.setText("Assistente pessoal de IA")
        self._log._ai_name_lc = self._assistant_name.lower()
        self.hud._assistant_name = display

        # Voice change → persist and, if it actually changed, rebuild the Live
        # session so the new voice takes effect (it's fixed at connect time).
        voice_changed = False
        if voice:
            from memory.config_manager import get_voice, save_voice
            if voice != get_voice():
                save_voice(voice)
                voice_changed = True

        try:
            data = _read_full_config()
            data["assistant_name"] = self._assistant_name
            data["user_name"] = user_name.strip()
            API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
            self._log.append_log(f"SYS: Identity updated — {display}")
            if voice_changed:
                self._log.append_log(f"SYS: Voice set — {voice}")
        except Exception as e:
            self._log.append_log(f"ERR: Config save failed — {e}")

        if voice_changed and self.on_voice_change:
            self.on_voice_change()

    def _centre_overlay(self, ov) -> None:
        """Place a floating overlay in the middle of the HUD and show it."""
        cw = self.centralWidget()
        ov.adjustSize()
        ov.setGeometry(
            max(0, (cw.width()  - ov.width())  // 2),
            max(0, (cw.height() - ov.height()) // 2),
            ov.width(), ov.height(),
        )
        ov.show()
        ov.raise_()

    # ── Audio devices ────────────────────────────────────────────────────────

    def _open_audio_devices(self):
        ov = AudioDeviceOverlay(parent=self.centralWidget())
        ov.picked.connect(self._on_audio_devices_applied)
        self._centre_overlay(ov)
        self._audio_overlay = ov            # keep a reference so it isn't GC'd

    # JARVIS_STARTUP_AUTH_UI_V1
    def _show_startup_password(self, completed, result):
        """Show the boot password overlay on the Qt thread and return its choice."""
        try:
            old = getattr(self, "_startup_password_overlay", None)
            if old is not None:
                old.hide()
                old.deleteLater()

            overlay = StartupPasswordOverlay(
                title=str(result.get("title") or "Autenticação de inicialização"),
                detail=str(result.get("detail") or ""),
                parent=self.centralWidget(),
            )

            def finish(answer):
                try:
                    result["mode"] = str((answer or {}).get("mode") or "cancel")
                    result["password"] = str((answer or {}).get("password") or "")
                finally:
                    try:
                        current = getattr(self, "_startup_password_overlay", None)
                        if current is not None:
                            current.hide()
                            current.deleteLater()
                        self._startup_password_overlay = None
                    except Exception:
                        pass
                    completed.set()

            overlay.answered.connect(finish)
            self._startup_password_overlay = overlay
            self._centre_overlay(overlay)
            self.raise_()
            self.activateWindow()
            overlay.show()
            overlay.raise_()
            overlay.activateWindow()
            overlay._input.setFocus(Qt.FocusReason.OtherFocusReason)
        except Exception as exc:
            result["mode"] = "cancel"
            result["password"] = ""
            print(f"[PREBOOT] Falha ao exibir painel de senha: {type(exc).__name__}: {exc}", flush=True)
            completed.set()

    def _cancel_startup_password(self):
        """Close an expired boot prompt without leaving a stale overlay."""
        overlay = getattr(self, "_startup_password_overlay", None)
        if overlay is not None:
            try:
                overlay.hide()
                overlay.deleteLater()
            except Exception:
                pass
        self._startup_password_overlay = None

    def _shutdown_application(self):
        """Close the UI and Qt event loop after boot authentication is denied."""
        self._cancel_startup_password()
        try:
            self.close()
        finally:
            app = QApplication.instance()
            if app is not None:
                app.quit()

    def _show_password_prompt(self, completed, result):
        """Display the native PasswordPromptOverlay on the Qt main thread.

        ``result`` may carry optional keys:
          - title  : cabeçalho do painel
          - detail : linhas de contexto (produto, loja, orçamento…)
        On finish sets result['password'] / result['accepted'] and signals completed.
        """
        title = str(result.get("title") or "Digite a senha mestra para autorizar esta ação")
        detail = str(result.get("detail") or "")

        def _finish(password: str) -> None:
            pwd = (password or "").strip()
            result["password"] = pwd
            result["accepted"] = bool(pwd)
            try:
                ov = getattr(self, "_password_overlay", None)
                if ov is not None:
                    ov.hide()
                    ov.deleteLater()
                    self._password_overlay = None
            except Exception:
                pass
            completed.set()

        try:
            # Remove previous overlay if any
            old = getattr(self, "_password_overlay", None)
            if old is not None:
                try:
                    old.hide()
                    old.deleteLater()
                except Exception:
                    pass
                self._password_overlay = None

            ov = PasswordPromptOverlay(title=title, detail=detail, parent=self.centralWidget())
            ov.submitted.connect(_finish)
            self._centre_overlay(ov)
            self._password_overlay = ov
            try:
                # Garante que a janela principal e o overlay fiquem na frente
                self.raise_()
                self.activateWindow()
                ov.show()
                ov.raise_()
                ov.activateWindow()
                ov._input.setFocus(Qt.FocusReason.OtherFocusReason)
            except Exception:
                try:
                    ov._input.setFocus()
                except Exception:
                    pass
            try:
                self._log.append_log("SYS: Overlay de senha mestra aberto.")
            except Exception:
                pass
        except Exception as exc:
            # Fallback to QInputDialog if overlay fails
            try:
                password, accepted = QInputDialog.getText(
                    self,
                    "Verificação de segurança — J.A.R.V.I.S.",
                    title,
                    QLineEdit.EchoMode.Password,
                )
                result["password"] = str(password).strip() if accepted else ""
                result["accepted"] = bool(accepted and str(password).strip())
            except Exception as exc2:
                result["password"] = ""
                result["accepted"] = False
                result["error"] = f"{exc} | {exc2}"
            finally:
                completed.set()

    def _execute_ui_call(self, callback, completed, result):
        """Run a callable on the Qt owner thread and return its result safely."""
        try:
            result["value"] = callback()
        except Exception as exc:
            result["error"] = exc
        finally:
            completed.set()

    def _on_audio_devices_applied(self):
        self._log.append_log("SYS: Audio devices updated.")
        if self.on_audio_device_change:
            self.on_audio_device_change()

    # ── Memory panel ─────────────────────────────────────────────────────────

    def _open_memory_panel(self):
        ov = MemoryOverlay(parent=self.centralWidget())
        self._centre_overlay(ov)
        self._memory_overlay = ov

    # ── Irreversible-action confirmation ─────────────────────────────────────

    def _show_confirm_banner(self, title: str, detail: str):
        self._hide_confirm_banner()
        ov = ConfirmBanner(title, detail, parent=self.centralWidget())
        ov.answered.connect(self._on_confirm_answered)
        self._centre_overlay(ov)
        self._confirm_overlay = ov

    def _hide_confirm_banner(self):
        ov = getattr(self, "_confirm_overlay", None)
        if ov is not None:
            ov.hide()
            ov.deleteLater()
            self._confirm_overlay = None

    def _on_confirm_answered(self, accepted: bool):
        # Tear the banner down first: core.confirm.resolve() may be about to
        # shut the machine down, and a live widget mid-callback is not where you
        # want to be when that happens.
        self._hide_confirm_banner()
        try:
            from core.confirm import resolve
            resolve(bool(accepted))
        except Exception as e:
            self._log.append_log(f"ERR: Confirmation failed — {e}")

    def _show_update_review(self, title: str, summary: str, files):
        self._hide_confirm_banner()
        self._hide_update_review()
        ov = UpdateReviewOverlay(summary, list(files or []), parent=self.centralWidget())
        ov.answered.connect(self._on_update_review_answered)
        cw = self.centralWidget()
        ov.setGeometry(cw.rect())
        ov.show()
        ov.raise_()
        self._update_review_overlay = ov
        self._log.append_log(f"SYS: Revisão de atualização aberta — {title}")

    def _hide_update_review(self):
        ov = getattr(self, "_update_review_overlay", None)
        if ov is not None:
            ov.hide()
            ov.deleteLater()
            self._update_review_overlay = None

    def _on_update_review_answered(self, accepted: bool):
        self._hide_update_review()
        try:
            from core.confirm import resolve
            resolve(bool(accepted))
        except Exception as e:
            self._log.append_log(f"ERR: Update review failed — {e}")

    def _open_plugin_manager(self):
        plugins = self.get_plugins() if self.get_plugins else []
        cw = self.centralWidget()
        ov = PluginManagerOverlay(plugins, parent=cw)
        ov.adjustSize()
        ov.setGeometry(
            (cw.width()  - ov.width())  // 2,
            (cw.height() - ov.height()) // 2,
            ov.width(), ov.height(),
        )
        ov.show()
        ov.raise_()
        self._plugin_manager_overlay = ov   # keep a reference so it isn't GC'd

    def _open_plugin_settings(self):
        sections = self.get_plugin_settings() if self.get_plugin_settings else []
        cw = self.centralWidget()
        ov = PluginSettingsOverlay(sections, parent=cw)
        ow = PluginSettingsOverlay._OW
        oh = min(560, cw.height() - 16)
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.show()
        ov.raise_()
        self._plugin_settings_overlay = ov   # keep a reference so it isn't GC'd

    # ── Clipboard intelligence ───────────────────────────────────────────────────

    def _on_clipboard_changed(self):
        try:
            text = QApplication.clipboard().text().strip()
            if len(text) >= 10:
                self._clipboard_sig.emit(text)
        except Exception:
            pass

    def _show_clipboard_panel(self, text: str):
        self._clipboard_panel.show_clipboard(text)
        self._position_clipboard_panel()

    def _position_clipboard_panel(self):
        cw = self.centralWidget()
        pw = ClipboardPanel._W
        ph = self._clipboard_panel.sizeHint().height() or ClipboardPanel._H
        x = (cw.width() - pw) // 2
        y = cw.height() - ph - 6
        self._clipboard_panel.setGeometry(x, y, pw, ph)
        self._clipboard_panel.raise_()

    def _on_clipboard_action(self, cmd: str):
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(cmd,), daemon=True).start()

    # ────────────────────────────────────────────────────────────────────────────

    def _do_interrupt(self):
        if self.on_interrupt:
            self.on_interrupt()

    def _toggle_mute(self):
        # A deliberate press settles the question: whatever the video did, or is
        # about to do, the user has now said what they want.
        self._video_auto_muted = False
        self._set_muted(not self._muted)

    def _set_muted(self, muted: bool, note: str = ""):
        muted = bool(muted)
        if muted == self._muted:
            return
        self._muted = muted
        self.hud.muted = muted
        self._style_mute_btn()
        if muted:
            self._apply_state("MUTED")
            self._log.append_log("SYS: Microfone silenciado." + (f" {note}" if note else ""))
        else:
            self._apply_state("LISTENING")
            self._log.append_log("SYS: Microfone ativo." + (f" {note}" if note else ""))

    def _style_mute_btn(self):
        if self._muted:
            self._mute_btn.setText("MICROFONE SILENCIADO")
            self._mute_btn.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PRI_GHO}; color: {C.TEXT_BAD};
                    border: 1px solid {C.MUTED_C}; border-radius: 3px;
                }}
            """)
        else:
            self._mute_btn.setText("MICROFONE ATIVO")
            self._mute_btn.setStyleSheet(f"""
                QPushButton {{
                    background: {C.PRI_GHO}; color: {C.TEXT_GOOD};
                    border: 1px solid {C.GREEN}; border-radius: 3px;
                }}
                QPushButton:hover {{ background: {C.PANEL2}; }}
            """)

    def _send(self):
        txt = self._input.text().strip()
        if not txt: return
        self._input.clear()
        self._log.append_log(f"You: {txt}")
        if self.on_text_command:
            threading.Thread(target=self.on_text_command, args=(txt,), daemon=True).start()

    def _apply_state(self, state: str):
        self.hud.state    = state
        self.hud.speaking = (state == "SPEAKING")
        # Mirror status on the clean minimal label
        if getattr(self, "_min_status", None) is not None:
            nomes = {
                "LISTENING": "ouvindo",
                "SPEAKING": "falando",
                "THINKING": "pensando",
                "PROCESSING": "processando",
                "SLEEPING": "em espera",
                "MUTED": "mudo",
            }
            self._min_status.setText(nomes.get(state, (state or "").lower()))

    def _check_config(self) -> bool:
        """True se ja existe API (env/vault/json) e SO configurado.

        secrets.migrate_plain_secrets() limpa gemini_api_key do api_keys.json
        apos migrar para o vault — por isso NAO basta olhar o JSON em texto.
        """
        key = ""
        try:
            from core.secrets import gemini_api_key, load_dotenv_once
            load_dotenv_once()
            key = (gemini_api_key() or "").strip()
        except Exception:
            key = ""

        if not key and API_FILE.exists():
            try:
                d = json.loads(API_FILE.read_text(encoding="utf-8"))
                key = (d.get("gemini_api_key") or "").strip()
            except Exception:
                key = ""

        if not key:
            return False

        os_name = ""
        if API_FILE.exists():
            try:
                d = json.loads(API_FILE.read_text(encoding="utf-8"))
                os_name = (d.get("os_system") or "").strip().lower()
            except Exception:
                os_name = ""

        if not os_name or os_name == "auto":
            os_name = {"Windows": "windows", "Darwin": "mac", "Linux": "linux"}.get(
                platform.system(), "windows"
            )
            try:
                os.makedirs(CONFIG_DIR, exist_ok=True)
                data = {}
                if API_FILE.exists():
                    try:
                        data = json.loads(API_FILE.read_text(encoding="utf-8"))
                    except Exception:
                        data = {}
                if not isinstance(data, dict):
                    data = {}
                data["os_system"] = os_name
                API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
            except Exception:
                pass

        return True

    def _show_setup(self):
        ov = SetupOverlay(self.centralWidget())
        cw = self.centralWidget()
        ow, oh = 460, 390
        ov.setGeometry(
            (cw.width()  - ow) // 2,
            (cw.height() - oh) // 2,
            ow, oh,
        )
        ov.done.connect(self._on_setup_done)
        ov.show()
        self._overlay = ov

    def _on_setup_done(self, key: str, os_name: str):
        os.makedirs(CONFIG_DIR, exist_ok=True)
        # Merge into existing config so providers / pipeline defaults are kept
        try:
            data = json.loads(API_FILE.read_text(encoding="utf-8")) if API_FILE.exists() else {}
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        data["gemini_api_key"] = key
        data["os_system"] = os_name
        # Ensure local-voice pipeline remains the default when first setting up
        providers = data.get("providers")
        if not isinstance(providers, dict):
            providers = {}
        if not providers.get("mode"):
            providers["mode"] = "pipeline"
            providers.setdefault("pipeline", {
                "stt": "stt_whisper",
                "llm": "llm_openai",
                "tts": "tts_system",
            })
            providers.setdefault("creds", {
                "stt_whisper": {
                    "backend": "local", "model_size": "base",
                    "device": "cpu", "compute_type": "int8", "beam_size": 1,
                },
                "llm_openai": {
                    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
                    "model": "gemini-2.5-flash",
                },
                "tts_system": {},
            })
            data["providers"] = providers
        API_FILE.write_text(json.dumps(data, indent=4), encoding="utf-8")
        self._ready = True
        if self._overlay:
            self._overlay.hide()
            self._overlay = None
        self._apply_state("LISTENING")
        self._assistant_name = _read_full_config().get("assistant_name", "MARK LXI") or "J.A.R.V.I.S."
        self._log.append_log(f"SYS: Inicializado. Sistema={os_name.upper()}. {self._assistant_name} conectado.")


    def _open_providers(self):
        """Open the engine panel. Everything it needs is imported on this call.

        A failure here must not take the drawer with it — the folder can be
        deleted, which is the point of it being a folder, and the honest answer
        to that is a line in the log rather than a traceback.
        """
        try:
            ov = ProvidersOverlay(parent=self.centralWidget())
        except ImportError:
            self._log.append_log(
                "SYS: A pasta providers não está instalada — "
                "o assistente roda no Gemini Live.")
            return
        except Exception as e:
            self._log.append_log(f"SYS: Configuração de provedores indisponível: {e}")
            return
        ov.changed.connect(self._on_providers_applied)
        self._centre_overlay(ov)
        self._providers_overlay = ov

    def _on_providers_applied(self):
        """Rebuild the session so the new engine takes over."""
        self._log.append_log("SYS: Configuração do motor salva — reconectando.")
        if self.on_audio_device_change:
            self.on_audio_device_change()


    def show_biometrics_overlay(self) -> None:
        """Show full-window biometric modal (call from any thread via invoke)."""
        def _show():
            try:
                self._bio_overlay.setGeometry(self.rect())
                self._bio_overlay.show()
                self._bio_overlay.raise_()
            except Exception:
                pass
        QTimer.singleShot(0, _show)

    def hide_biometrics_overlay(self) -> None:
        def _hide():
            try:
                self._bio_overlay.hide()
            except Exception:
                pass
        QTimer.singleShot(0, _hide)

    def set_biometrics_phase(self, phase: str, status: str, progress: float = 0.0) -> None:
        try:
            self._bio_overlay.set_phase(phase, status, progress)
        except Exception:
            pass

    def wait_biometrics_retry(self, reason: str) -> bool:
        """Block (worker thread) until user clicks Tentar Novamente or timeout."""
        try:
            return bool(self._bio_overlay.wait_retry(str(reason)))
        except Exception:
            return False


class _RootShim:
    def __init__(self, app: QApplication):
        self._app = app
    def mainloop(self):
        self._app.exec()
    def protocol(self, *_):
        pass



class JarvisUI:
    def __init__(self, face_path: str, size=None):
        self._app = QApplication.instance() or QApplication(sys.argv)
        self._app.setStyle("Fusion")
        self._win = MainWindow(face_path)
        self.root = _RootShim(self._app)
        self._win.show()

    @property
    def muted(self) -> bool:
        return self._win._muted

    @muted.setter
    def muted(self, v: bool):
        if v != self._win._muted:
            self._win._toggle_mute()

    @property
    def current_file(self) -> str | None:
        return self._win._drop_zone.current_file()

    @property
    def on_text_command(self):
        return self._win.on_text_command

    @on_text_command.setter
    def on_text_command(self, cb):
        self._win.on_text_command = cb

    @property
    def on_remote_clicked(self):
        return self._win.on_remote_clicked

    @on_remote_clicked.setter
    def on_remote_clicked(self, cb):
        self._win.on_remote_clicked = cb

    @property
    def on_interrupt(self):
        return self._win.on_interrupt

    @on_interrupt.setter
    def on_interrupt(self, cb):
        self._win.on_interrupt = cb

    @property
    def on_voice_change(self):
        return self._win.on_voice_change

    @on_voice_change.setter
    def on_voice_change(self, cb):
        self._win.on_voice_change = cb

    @property
    def on_audio_device_change(self):
        return self._win.on_audio_device_change

    @on_audio_device_change.setter
    def on_audio_device_change(self, cb):
        self._win.on_audio_device_change = cb

    # JARVIS_STARTUP_AUTH_UI_V1
    def request_startup_password(
        self,
        timeout: float = 600.0,
        title: str = "Autenticação de inicialização",
        detail: str = "",
    ) -> dict | None:
        """Request startup authentication through the visible UI.

        Returns {mode: text|voice|cancel, password: str}; the caller validates
        the password. This method is safe to call from the boot worker thread.
        """
        result = {
            "mode": "cancel",
            "password": "",
            "title": str(title or "Autenticação de inicialização"),
            "detail": str(detail or ""),
        }
        completed = threading.Event()
        if QThread.currentThread() == self._win.thread():
            self._win._show_startup_password(completed, result)
        else:
            self._win._startup_password_sig.emit(completed, result)

        if not completed.wait(max(1.0, float(timeout))):
            try:
                self.run_on_ui_thread(self._win._cancel_startup_password, timeout=3.0)
            except Exception:
                pass
            return None
        return {"mode": result.get("mode") or "cancel",
                "password": result.get("password") or ""}

    def request_quit(self) -> None:
        """Ask the UI thread to close the app after rejected boot authentication."""
        self._win._shutdown_sig.emit()

    def request_owner_password(
        self,
        timeout: float = 90.0,
        title: str = "",
        detail: str = "",
    ) -> str | None:
        """Ask for the master password in the native UI overlay; safe from worker threads.

        title/detail are shown on the PasswordPromptOverlay (ex.: produto, loja, orçamento).
        """
        result = {
            "password": "",
            "accepted": False,
            "title": str(title or ""),
            "detail": str(detail or ""),
        }
        if QThread.currentThread() == self._win.thread():
            self._win._show_password_prompt(threading.Event(), result)
            return result.get("password") if result.get("accepted") else None
        completed = threading.Event()
        self._win._password_prompt_sig.emit(completed, result)
        if not completed.wait(max(1.0, float(timeout))):
            return None
        return result.get("password") if result.get("accepted") else None

    def run_on_ui_thread(self, callback, timeout: float = 180.0):
        """Execute Qt-sensitive work on the GUI thread (used by hot_reload)."""
        if QThread.currentThread() == self._win.thread():
            return callback()
        completed = threading.Event()
        result = {}
        self._win._ui_call_sig.emit(callback, completed, result)
        if not completed.wait(max(1.0, float(timeout))):
            raise TimeoutError("a interface não respondeu à solicitação na thread principal")
        if "error" in result:
            raise result["error"]
        return result.get("value")

    def show_action_result(self, level: str, message: str) -> None:
        """Thread-safe action feedback; falls back to the persistent UI log."""
        level_text = str(level or "info").strip().upper()[:16]
        msg = str(message or "").strip()[:700]
        if msg:
            self._win._log_sig.emit(f"SYS: [{level_text}] {msg}")

    def show_confirm(self, title: str, detail: str) -> None:
        """Thread-safe: raise the irreversible-action gate. Called from action
        handlers running in executor threads, so it goes through a signal."""
        self._win._confirm_sig.emit(str(title)[:120], str(detail)[:300])

    def show_update_review(self, title: str, summary: str, files) -> None:
        """Thread-safe: display the update diff and human approval buttons."""
        self._win._update_review_sig.emit(str(title or "")[:120],
                                          str(summary or "")[:800],
                                          list(files or []))

    def hide_confirm(self) -> None:
        """Thread-safe: take the gate down."""
        self._win._confirm_hide_sig.emit()

    @property
    def get_plugins(self):
        return self._win.get_plugins

    @get_plugins.setter
    def get_plugins(self, cb):
        self._win.get_plugins = cb

    @property
    def get_plugin_settings(self):
        return self._win.get_plugin_settings

    @get_plugin_settings.setter
    def get_plugin_settings(self, cb):
        self._win.get_plugin_settings = cb

    @property
    def on_wake_toggle(self):
        return self._win.on_wake_toggle

    @on_wake_toggle.setter
    def on_wake_toggle(self, cb):
        self._win.on_wake_toggle = cb

    @property
    def on_wake_manual(self):
        return self._win.on_wake_manual

    @on_wake_manual.setter
    def on_wake_manual(self, cb):
        self._win.on_wake_manual = cb

    @property
    def wake_get_state(self):
        return self._win.wake_get_state

    @wake_get_state.setter
    def wake_get_state(self, cb):
        self._win.wake_get_state = cb

    def set_audio_level(self, level: float) -> None:
        """Thread-safe: feed a 0.0–1.0 live audio level to the HUD waveform.
        Called from the audio threads; a plain float store is atomic under the
        GIL, so no signal/lock is needed for this cosmetic value."""
        try:
            self._win.hud.set_audio_level(level)
        except Exception:
            pass

    def glance(self, dx: float, dy: float, hold: float = 1.1) -> None:
        """Ask the avatar to look somewhere for a moment (see HoloAvatar.glance)."""
        try:
            if self._avatar is not None:
                self._avatar.glance(dx, dy, hold)
        except Exception:
            pass

    @property
    def ptt_hold(self):
        return self._win.ptt_hold

    @ptt_hold.setter
    def ptt_hold(self, cb):
        self._win.ptt_hold = cb

    @property
    def on_push_to_talk(self):
        return self._win.on_push_to_talk

    @on_push_to_talk.setter
    def on_push_to_talk(self, cb):
        self._win.on_push_to_talk = cb

    def push_visemes(self, frames, hop: float, at: float) -> None:
        """Thread-safe: post a schedule of (level, openness, width) mouth frames
        for JARVIS's own speech. `at` is the wall-clock time the batch begins to
        sound, not the time of the call. See HudCanvas.push_visemes()."""
        try:
            self._win.hud.push_visemes(frames, hop, at)
        except Exception:
            pass

    def notify_phone_connected(self) -> None:
        self._win.notify_phone_connected()

    def set_state(self, state: str):
        self._win._state_sig.emit(state)


    def show_biometrics_overlay(self) -> None:
        self._win.show_biometrics_overlay()

    def hide_biometrics_overlay(self) -> None:
        self._win.hide_biometrics_overlay()

    def set_biometrics_phase(self, phase: str, status: str, progress: float = 0.0) -> None:
        self._win.set_biometrics_phase(phase, status, progress)

    def wait_biometrics_retry(self, reason: str) -> bool:
        return self._win.wait_biometrics_retry(reason)

    def write_log(self, text: str):
        self._win._log_sig.emit(text)

    def wait_for_api_key(self):
        while not self._win._ready:
            time.sleep(0.1)

    def show_content(self, title: str, text: str):
        """Thread-safe: display content in the panel below the HUD."""
        self._win._content_sig.emit(title[:48], text[:4000])

    def show_quiz(self, topic: str, questions, grade=None) -> None:
        """Thread-safe: put an interactive quiz on the board.

        `grade(question, given)` decides each answer — the plugin supplies it so
        the marking rules live with the questions rather than being duplicated
        here. Returning None from it means "JARVIS should judge this one", which
        is how open answers and near-miss gap-fills are handled.

        Returns immediately: the user answers at their own pace and the finished
        result is delivered back through on_text_command.
        """
        self._win._quiz_sig.emit(str(topic or ""), list(questions or []), grade)

    def hide_quiz(self) -> None:
        """Thread-safe: clear any quiz currently on the board."""
        self._win._quiz_hide_sig.emit()

    def show_review(self, title: str, summary: str, findings, unclear=None) -> None:
        """Thread-safe: lay a document review into the panel below the HUD.

        `findings` is a list of {heading, detail, severity, quote, suggestion};
        severity is one of 'serious' / 'caution' / 'note' and decides colour and
        order here, so the caller supplies no styling of its own.
        """
        self._win._review_sig.emit(str(title or ""), str(summary or ""),
                                   list(findings or []), list(unclear or []))

    def prompt_reconfig(self):
        """Thread-safe: show the API key setup overlay (e.g. after an auth error)."""
        self._win._ready = False
        self._win._reconfig_sig.emit()

    def show_camera_frame(self, img_bytes: bytes):
        """Thread-safe: show a webcam frame in the small overlay (screen captures)."""
        self._win._camera_sig.emit(img_bytes)

    def show_video(self, source: str, title: str = "", muted: bool = True,
                   audio_source: str = "") -> None:
        """Thread-safe: play a video where the avatar normally is.

        `source` is a local path or a direct media URL. `audio_source` is for
        the case where the sound arrives as its own stream — YouTube serves no
        combined format any more — and when it is given the two are played
        together and kept in step.

        Muted by default, and that is a decision rather than a default: a
        soundtrack talking over JARVIS is the one way this could make the
        assistant worse. The user turns sound on from the header button or by
        asking, and closes it the same two ways.
        """
        self._win._video_open_sig.emit(str(source or ""), str(title or ""),
                                       bool(muted), str(audio_source or ""))

    def stop_video(self) -> None:
        """Thread-safe: close the video and give the HUD back to the avatar."""
        self._win._video_close_sig.emit()

    def set_video_muted(self, muted: bool) -> None:
        """Thread-safe: silence or unsilence whatever is playing."""
        self._win._video_mute_sig.emit(bool(muted))

    def video_is_playing(self) -> bool:
        return bool(self._win.video_is_playing())

    def start_camera_stream(self) -> None:
        """Thread-safe: start live camera feed in the full HUD area."""
        self._win.start_camera_stream()

    def stop_camera_stream(self) -> None:
        """Thread-safe: stop the live camera feed."""
        self._win.stop_camera_stream()

    @property
    def assistant_name(self) -> str:
        return self._win._assistant_name

    def start_speaking(self):
        self.set_state("SPEAKING")

    def stop_speaking(self):
        if not self.muted:
            self.set_state("LISTENING")
