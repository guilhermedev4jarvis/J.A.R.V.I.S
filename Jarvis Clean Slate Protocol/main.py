from __future__ import annotations

import os as _os
import sys
import os
import webbrowser
import subprocess

from torch import det

# Verifica se o script foi iniciado em segundo plano com a flag de espera
is_background = "--background" in sys.argv
wait_trigger = "--wait-trigger" in sys.argv

print(f"Modo segundo plano: {is_background}, Aguardar gatilho: {wait_trigger}")

# MediaPipe / TFLite print C++ warnings ("W0000 … inference_feedback_manager.cc …") straight to stderr — keep the console clean.
_os.environ.setdefault("GLOG_minloglevel", "3")
_os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
_os.environ.setdefault("ABSL_MIN_LOG_LEVEL", "3")

import platform as _platform
import subprocess as _subprocess

if _platform.system() == "Windows":
    _OrigPopen = _subprocess.Popen

    class _Popen(_OrigPopen):
        def __init__(self, args, **kw):
            kw["creationflags"] = kw.get("creationflags", 0) | _subprocess.CREATE_NO_WINDOW
            kw.pop("startupinfo", None)
            super().__init__(args, **                       kw)

    _subprocess.Popen = _Popen

import sys as _sys

for _stream in ("stdout", "stderr"):
    try:
        _s = getattr(_sys, _stream, None)
        if _s is not None and hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import asyncio
import re
import threading
import time
import json
import sys
import traceback
from datetime import datetime
from pathlib import Path

import numpy as np


class _LazyModule:
    """Imports the real module on first attribute access (keeps startup fast)."""
    def __init__(self, name):
        self.__dict__["_name"] = name
        self.__dict__["_mod"] = None

    def _load(self):
        m = self.__dict__["_mod"]
        if m is None:
            import importlib
            m = importlib.import_module(self.__dict__["_name"])
            self.__dict__["_mod"] = m
        return m

    def __getattr__(self, item):
        return getattr(self._load(), item)


sd = _LazyModule("sounddevice")
genai = _LazyModule("google.genai")
types = _LazyModule("google.genai.types")


def _prewarm_heavy_imports():
    """Load the heavy SDKs in the background while the window is being built."""
    for m in (genai, types, sd):
        try:
            m._load()
        except Exception:
            pass

from ui import JarvisUI
from memory.memory_manager import (
    load_memory, update_memory, format_memory_for_prompt,
    save_session_summary, pop_last_session,
    search_memory, set_trim_notifier,
)

try:
    from core.clap_verifier import ClapVerifier
except ModuleNotFoundError as _clap_import_error:
    if _clap_import_error.name != "core.clap_verifier":
        raise
    try:
        from core.Clap_Verifier import ClapVerifier
    except ModuleNotFoundError as _legacy_clap_import_error:
        if _legacy_clap_import_error.name != "core.Clap_Verifier":
            raise

        class ClapVerifier:
            """Fallback: mantém o J.A.R.V.I.S. funcional sem detecção por palmas."""
            def __init__(self, reference_path=None, threshold=0.80, sr=16000):
                self.reference_path = reference_path
                self.threshold = threshold
                self.sr = sr
                self.ref_audio = None

            def verify(self, indata):
                return False

        print("[JARVIS] ClapVerifier indisponível; ativação por palmas desabilitada.")
from core.screen_processor import _capture_camera, _capture_screen
from core.system_monitor import SystemMonitor, get_system_status
from core.proactive import ProactiveEngine
from core.background_monitor import (
    add_monitor, remove_monitor, list_monitors, check_all as monitor_check_all,
)
from actions.web_search        import _news as _fetch_news_sync
from memory.config_manager     import (
    get_brief_enabled, get_media_resolution, get_proactive_audio_enabled,
    get_push_to_talk_enabled, get_thinking_enabled, get_turn_tuning, get_voice,
    get_wake_word_enabled, save_wake_word_enabled,    get_input_device, get_output_device,
)

from core.plugin_loader        import discover_plugins
from core                      import undo as undo_stack
from core                      import confirm as confirm_gate
from core                      import audio_devices
from core.action_loader        import discover_actions
from core.echo                 import EchoGuard
from core.viseme               import VisemeStream
from core.wake_word            import (
    WakeWordDetector, is_ready as wake_is_ready, install_and_download as wake_install,
)

WAKE_SLEEP_TIMEOUT = 120.0

from core.common_utils import project_root as get_base_dir


def get_resource_dir():
    """Read-only bundled resources (PyInstaller _MEIPASS / _internal)."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(sys.executable).resolve().parent / "_internal"
    return Path(__file__).resolve().parent

BASE_DIR        = get_base_dir()
RESOURCE_DIR    = get_resource_dir()
API_CONFIG_PATH = BASE_DIR / "config" / "api_keys.json"
_prompt_candidates = [
    RESOURCE_DIR / "core" / "prompt.txt",
    BASE_DIR / "core" / "prompt.txt",
    BASE_DIR / "_internal" / "core" / "prompt.txt",
]
PROMPT_PATH = next((p for p in _prompt_candidates if p.is_file()), _prompt_candidates[0])
LIVE_MODEL          = "models/gemini-3.1-flash-live-preview"
CHANNELS            = 1
SEND_SAMPLE_RATE    = 16000 
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE          = 1024

_LEVEL_FLOOR = 60.0
_LEVEL_FULL  = 2600.0

def _pcm_level(samples) -> float:
    """Map a block of int16 PCM samples to a 0.0–1.0 loudness level for the HUD\n    waveform. Returns 0.0 on empty/invalid input so it can never raise."""
    try:
        x = np.asarray(samples, dtype=np.float32)
        if x.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(x * x)))
    except Exception:
        return 0.0
    if rms <= _LEVEL_FLOOR:
        return 0.0
    return min(1.0, (rms - _LEVEL_FLOOR) / (_LEVEL_FULL - _LEVEL_FLOOR))

_TAIL_MARGIN = 0.25

_VIS_WIN = 1024
_VIS_HOP = 480

_FIRST_SOUND = CHUNK_SIZE / RECEIVE_SAMPLE_RATE
_CURSOR_SLACK = 0.15

def _pcm_visemes(samples, sr: int = 24000):
    """Slice a PCM block into (level, openness, width) frames, one per 20 ms.\n\n    Returns [] on anything unexpected — the mouth falls back to loudness-only\n    articulation rather than the caller having to handle an error.\n    """
    try:
        x = np.asarray(samples, dtype=np.float32)
        if x.size < _VIS_WIN:
            return []
        win = np.hanning(_VIS_WIN).astype(np.float32)
        freqs = np.fft.rfftfreq(_VIS_WIN, 1.0 / sr)
        b_f1_lo = (freqs >= 150) & (freqs < 450)
        b_f1_hi = (freqs >= 450) & (freqs < 1100)
        b_f2_bk = (freqs >= 600) & (freqs < 1300)
        b_f2_fr = (freqs >= 1700) & (freqs < 3200)
        b_hiss = (freqs >= 3800) & (freqs < 8000)

        out = []
        for start in range(0, x.size, _VIS_HOP):
            level = _pcm_level(x[start:start + _VIS_HOP])
            seg = x[start:start + _VIS_WIN]
            if seg.size < _VIS_WIN:
                seg = np.concatenate([seg, np.zeros(_VIS_WIN - seg.size,
                                                    dtype=np.float32)])
            if level <= 0.0:
                out.append((0.0, 0.0, 0.0))
                continue
            mag = np.abs(np.fft.rfft((seg - seg.mean()) * win))
            f1l, f1h = float(mag[b_f1_lo].sum()), float(mag[b_f1_hi].sum())
            f2b, f2f = float(mag[b_f2_bk].sum()), float(mag[b_f2_fr].sum())
            hiss = float(mag[b_hiss].sum())

            openness = f1h / (f1l + f1h + 1e-6)
            width = (f2f - f2b) / (f2f + f2b + 1e-6)
            width *= (1.0 - openness) ** 0.8
            h = hiss / (f1l + f1h + f2b + f2f + hiss + 1e-6)
            openness *= 1.0 - 0.65 * min(1.0, h * 2.5)
            out.append((level,
                        float(min(1.0, max(0.0, openness))),
                        float(min(1.0, max(-1.0, width)))))
        return out
    except Exception:
        return []

def _describe_tools(declarations) -> str:
    lines = []
    for d in declarations or ():
        try:
            name = d.get("name") if isinstance(d, dict) else getattr(d, "name", None)
            desc = (d.get("description") if isinstance(d, dict)
                    else getattr(d, "description", "")) or ""
        except Exception:
            continue
        if not name:
            continue
        desc = " ".join(str(desc).split())
        lines.append(f"- {name}: {desc[:150]}" if desc else f"- {name}")
    return "\n".join(lines)

def _describe_limits(has_vision: bool, has_mic: bool) -> str:
    out = [
        "- Anything not listed above is outside your reach. Say so in one clause "
        "and offer the nearest thing you can actually do — never mime an action "
        "you cannot take, and never report a result you did not get.",
        "- You act on this machine only. You cannot reach the user's other "
        "devices, accounts or hardware except through the tools listed above.",
        "- You remember what is in the memory block and what has been said this "
        "session. Anything else you were told before is gone unless it was saved.",
    ]
    if has_vision:
        out.append(
            "- Your sight is not continuous. You see nothing until you call a "
            "vision tool, and then only that single frame at that moment — you "
            "cannot watch, monitor or notice something changing on screen.")
    else:
        out.append("- You have no sight at all in this build.")
    if has_mic:
        out.append(
            "- You hear nothing while the microphone is muted, and you cannot "
            "unmute it yourself.")
    return "\n".join(out)

def _render_prompt(template: str, values: dict) -> str:
    out = template or ""
    for key, val in values.items():
        out = out.replace("{" + key + "}", str(val))
    return out

from functools import partial
from core.common_utils import read_gemini_api_key
_get_api_key = partial(read_gemini_api_key, API_CONFIG_PATH)


def _load_system_prompt() -> str:
    try:
        return PROMPT_PATH.read_text(encoding="utf-8")
    except Exception:
        return (
            "You are JARVIS, Tony Stark's AI assistant. "
            "Be concise, direct, and always use the provided tools to complete tasks. "
            "Never simulate or guess results — always call the appropriate tool."
        )

_CTRL_RE = re.compile(r"<ctrl\d+>", re.IGNORECASE)

_REPEAT_MIN = 12

def _is_repeat_chunk(txt: str, buf: list) -> bool:
    if len(txt) < _REPEAT_MIN:
        return bool(buf) and txt == buf[-1]
    joined = " ".join(buf)
    return txt in joined

def _clean_transcript(text: str) -> str:    
    text = _CTRL_RE.sub("", text)
    text = re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)
    return text.strip()

TOOL_DECLARATIONS = [
    {
        "name": "system_status",
        "description": (
            "Returns real-time system metrics: CPU usage, RAM, GPU load, CPU temperature, "
            "uptime, and process count. Use when the user asks about computer performance, "
            "temperature, memory, or resource usage."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
        "name": "screen_process",
        "description": (
            "Captures the screen or webcam image and lets you analyze it. "
            "MUST be called when user asks what is on screen, what you see, "
            "look at camera, analyze my screen, etc. Also use it to EXPLAIN what is on screen: an error message or "
            "dialog ('what does this error mean', 'how do I fix this'), code, a chart, a form, a web page, or text "
            "in another language ('translate what is on my screen'). Put the user's question in `text`. "
            "You have NO visual ability without this tool. "
            "After the image is captured it is sent directly to you — describe what you see and answer the user's question. "
            "When using camera: the live view stays open until the user explicitly says close it (close_camera) — "
            "never close it yourself. Use angle='camera' whenever the user shows something to the camera: a board, "
            "paper, notebook, handwriting, an equation or a problem ('solve this', 'what's written here', "
            "'yechib ber', 'doskada nima yozilgan')."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "angle": {"type": "STRING", "description": "'screen' to capture display, 'camera' for webcam. Default: 'screen'"},
                "text":  {"type": "STRING", "description": "The question or instruction about the captured image"}
            },
            "required": ["text"]
        }
    },
    {
        "name": "open_camera",
        "description": (
            "Opens the live camera view on screen WITHOUT analysing anything, and keeps it open until the user asks "
            "to close it. Call when the user says (in ANY language): open the camera, turn on camera, show me the "
            "camera, kamerani och, kamerani yoq. Optionally open it directly in full screen."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "fullscreen": {"type": "BOOLEAN", "description": "true to open it in full screen right away"}
        }, "required": []}
    },
    {
        "name": "camera_fullscreen",
        "description": (
            "Makes the live camera view full screen (on=true) or returns it to the small panel (on=false). "
            "Call when the user says (in ANY language): camera full screen, make it bigger, fullscreen, "
            "kamerani to'liq ekran qil, kattalashtir; and with on=false for: exit full screen, make it smaller, "
            "kichraytir, oddiy holatga qaytar. Opens the camera first if it is closed."
        ),
        "parameters": {"type": "OBJECT", "properties": {
            "on": {"type": "BOOLEAN", "description": "true = full screen, false = back to the small panel. Default true."}
        }, "required": []}
    },
    {
        "name": "close_camera",
        "description": (
            "Closes the live camera view shown on screen. "
            "Call ONLY when the user says (in ANY language): close camera, stop camera, "
            "turn off camera, kamerani yop, kamerani o'chir, that's creepy, etc."
        ),
        "parameters": {"type": "OBJECT", "properties": {}, "required": []}
    },
    {
        "name": "manage_monitor",
        "description": (
            "Add, remove, or list background monitoring topics. "
            "JARVIS checks these topics once a day and alerts the user when there is a new development. "
            "Use 'add' when the user says 'monitor X', 'track X', 'follow X'. "
            "Use 'remove' when the user says 'stop monitoring X'. "
            "Use 'list' when the user asks what is being monitored. "
            "Do NOT add crypto, financial, or trading topics."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type":        "STRING",
                    "description": "add | remove | list",
                },
                "topic": {
                    "type":        "STRING",
                    "description": "Topic to monitor or stop monitoring (e.g. 'space exploration', 'AI news')",
                },
            },
            "required": ["action"],
        },
    },
    {
        "name": "shutdown_jarvis",
        "description": (
            "Shuts down the assistant completely. "
            "Call this when the user expresses intent to end the conversation, "
            "close the assistant, say goodbye, or stop Jarvis. "
            "The user can say this in ANY language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {},
        }
    },
    {
        "name": "save_memory",
        "description": (
            "Save an important personal fact about the user to long-term memory. "
            "Call this silently whenever the user reveals something worth remembering: "
            "name, age, city, job, preferences, hobbies, relationships, projects, or future plans. "
            "Do NOT call for: weather, reminders, searches, or one-time commands. "
            "Do NOT announce that you are saving — just call it silently. "
            "Values must be in English regardless of the conversation language."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "category": {
                    "type": "STRING",
                    "description": (
                        "identity — name, age, birthday, city, job, language, nationality | "
                        "preferences — favorite food/color/music/film/game/sport, hobbies | "
                        "projects — active projects, goals, things being built | "
                        "relationships — friends, family, partner, colleagues | "
                        "wishes — future plans, things to buy, travel dreams | "
                        "notes — habits, schedule, anything else worth remembering"
                    )
                },
                "key":   {"type": "STRING", "description": "Short snake_case key (e.g. name, favorite_food, sister_name)"},
                "value": {"type": "STRING", "description": "Concise value in English (e.g. Alex, pizza, older sister)"},
            },
            "required": ["category", "key", "value"]
        }
    },
    {
        "name": "recall_memory",
        "description": (
            "Look up a fact you have stored about the user but which is NOT in "
            "the memory block of your system prompt. "
            "The prompt lists the keys it did not have room for under "
            "'[ALSO REMEMBERED]' — if the user asks about anything named there, "
            "call this FIRST. "
            "Also call it before saying you do not know something personal, and "
            "when the user asks what you remember about them (leave query empty "
            "for everything). "
            "This is a local file search: it is instant and costs nothing."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": (
                        "Keyword to search for — a name, a topic, a category "
                        "(e.g. 'ayse', 'coffee', 'projects'). "
                        "Leave empty to list everything stored."
                    ),
                },
            },
            "required": [],
        },
    },
    {
        "name": "undo",
        "description": (
            "Reverse the last change YOU made to this computer — a file you "
            "moved, renamed, created or wrote, or a setting you changed such as "
            "volume, brightness, dark mode or WiFi. "
            "Call this whenever the user says undo, revert, take it back, put it "
            "back, cancel that, or tells you that you did the wrong thing, in ANY "
            "language. "
            "Use action='list' when they ask what can be undone. "
            "This only covers your own actions — it is not the Ctrl+Z of whatever "
            "application is on screen (that is computer_settings with action 'undo')."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "action": {
                    "type": "STRING",
                    "description": "undo (default) — reverse the last change | list — show what can be undone",
                },
            },
            "required": [],
        },
    },
]

class _ReconnectSignal(Exception):
    def __init__(self, keep_context: bool = True):
        super().__init__()
        self.keep_context = keep_context

def _is_reconnect_signal(exc: BaseException) -> bool:
    if isinstance(exc, _ReconnectSignal):
        return True
    if isinstance(exc, BaseExceptionGroup):
        return any(_is_reconnect_signal(sub) for sub in exc.exceptions)
    return False

def _keep_context_of(exc: BaseException) -> bool:
    if isinstance(exc, _ReconnectSignal):
        return getattr(exc, "keep_context", True)
    if isinstance(exc, BaseExceptionGroup):
        for sub in exc.exceptions:
            if _is_reconnect_signal(sub):
                return _keep_context_of(sub)
    return True

class JarvisLive:
    def __init__(self, ui: JarvisUI):

        self._clap_verifier = ClapVerifier(
    reference_path=str(BASE_DIR / "config" / "minha_palma.m4a"),
    threshold=0.80,
    sr=SEND_SAMPLE_RATE
)

        
        self.ui             = ui
        self._asst_name     = "JARVI    S"
        self.session              = None
        self.audio_in_queue       = None
        self.out_queue            = None
        self._loop                     = None
        self._shutdown_event = threading.Event()
        self._run_task = None
        self._is_speaking         = False
        self._speaking_lock       = threading.Lock()
        self._phone_active        = False
        self._pending_vision       = None
        self._vision_cam_active    = False
        self._vision_close_pending = False
        self._vision_last_time     = 0.0
        self._vision_busy          = False
        self._interrupted          = False
        self._visemes              = VisemeStream()
        self._last_out_logged      = ""
        self._ptt_enabled          = False
        self._ptt_held             = False
        self._ptt                  = None
        self._out_level            = 0.0
        self._echo                 = EchoGuard()
        self._out_latency          = 0.20
        self._tail_until           = 0.0
        self._play_cursor          = 0.0
        self.ui.on_push_to_talk   = self.set_push_to_talk
        self.ui.ptt_hold          = self._on_ptt
        self.ui.on_text_command   = self._on_text_command
        self.ui.on_remote_clicked = self._make_remote_key
        self.ui.on_interrupt      = self.interrupt
        self.ui.on_voice_change   = self._on_voice_change
        self.ui.on_audio_device_change = self._on_audio_device_change
        self._reconnect_event: asyncio.Event | None = None
        self._reconnect_keep = True

        self.is_background = "--background" in sys.argv
        self.wait_trigger = "--wait-trigger" in sys.argv

        self._resume_handle: str | None = None
        self._turn_done_event: asyncio.Event | None = None
        self._dashboard     = None
        self._pc_audio_capture = None
        self._briefing_sent    = False
        self._sys_monitor      = SystemMonitor()
        self._proactive        = ProactiveEngine()
        self._last_user_speech = time.monotonic()
        self._session_log: list[str] = []

        self._enhanced_live = True
        self._tuned_live    = True

        _base_dir = Path(__file__).resolve().parent
        _inline_names = {t["name"] for t in TOOL_DECLARATIONS}

        self._action_registry = discover_actions(
            actions_dir=_base_dir / "actions",
            reserved_names=_inline_names,
            logger=lambda msg: print(f"[Actions] {msg}"),
        )

        _core_names = _inline_names | self._action_registry.names()
        self._plugin_registry = discover_plugins(
            plugins_dir=_base_dir / "plugins",
            core_tool_names=_core_names,
            logger=lambda msg: print(f"[Plugins] {msg}"),
            notify=lambda msg: self.ui.write_log(f"SYS: {msg}"),
        )
        self.ui.get_plugins = self._plugin_registry.list_for_ui
        self.ui.get_plugin_settings = self._plugin_registry.settings_schemas
        self.ui.request_say = self.plugin_say

        self._net_fail         = 0            
        self._offline          = None         
        self._wake_enabled     = get_wake_word_enabled()
        self._awake            = not self._wake_enabled
        self._wake_detector: WakeWordDetector | None = None
        self._wake_sleep_timeout = WAKE_SLEEP_TIMEOUT
        self._ambient_triggers = None
        self._startup_music_started = False
        try:
            
            from core.ambient_triggers import AmbientTriggers
            from memory.config_manager import load_api_keys
            cfg = load_api_keys()
            model = cfg.get("wake_vosk_model", "")
            model = (Path(__file__).resolve().parent / model).resolve() if model else ""
            if model and not Path(model).is_dir():
                print(f"[JARVIS] Modelo Vosk não encontrado em: {model}")
                model = ""
            self._ambient_triggers = AmbientTriggers(
                self._on_ambient_activation, str(model) if model else "",
                logger=lambda msg: (print(msg), self.ui.write_log("SYS: " + msg)),
                armed=lambda: not self._awake)
            self._ambient_triggers.start()
            print("[JARVIS] Gatilhos de ativação (palmas / voz) ativos.")
            try:
                from core.screen_watch import ScreenWatch
                self._screen_watch = ScreenWatch(logger=lambda m: print(m))
                self._screen_watch.start()
                print("[JARVIS] ScreenWatch ativo (intervalo em config: screen_watch_interval_sec; 0=off).")
            except Exception as _sw:
                print(f"[JARVIS] ScreenWatch indisponivel: {_sw}")

        except Exception as exp:
            print(f"[JARVIS] Ativação adicional indisponível: {exp}")

        # Ctrl+Shift+J acorda no 2º plano (sem depender de palmas/mic)
        try:
            from core.global_hotkey import GlobalHotkey
            self._bg_wake_hotkey = GlobalHotkey(
                "ctrl+shift+j",
                lambda: self._on_ambient_activation("hotkey Ctrl+Shift+J"),
            )
            if self._bg_wake_hotkey.start():
                print("[JARVIS] Atalho global Ctrl+Shift+J ativo para acordar.")
            else:
                print(f"[JARVIS] Hotkey: {getattr(self._bg_wake_hotkey, 'error', 'falhou')}")
        except Exception as _hk:
            print(f"[JARVIS] Hotkey indisponivel: {_hk}")

        if get_push_to_talk_enabled():
            try:
                self.set_push_to_talk(True)
            except Exception as e:
                print(f"[JARVIS] ⚠ Push-to-talk unavailable: {e}")
        self.ui.wake_is_ready    = wake_is_ready
        self.ui.wake_get_state   = self._wake_state
        self.ui.on_wake_toggle   = self._ui_wake_toggle
        self.ui.on_wake_manual   = self._ui_wake_manual
        self.ui.on_wake_install  = self._ui_wake_install

    def _on_ambient_activation(self, reason: str) -> None:
        print(f"[JARVIS] Gatilho detectado: {reason}")
        if not self._awake:
            self.wake(reason=reason)
        else:
            print("[JARVIS] Já estava acordado; gatilho ignorado.")

    def _start_startup_music(self) -> None:
        try:
            result = self._play_favorite_music()
            self.ui.write_log("SYS: " + result)
        except Exception as exc:
            self.ui.write_log(f"SYS: Não foi possível iniciar a música: {exc}")

    def _play_favorite_music(self) -> str:
        import json
        import os
        import webbrowser
        from core.common_utils import project_root

        root = project_root()
        config_path = root / "config" / "api_keys.json"
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            if not isinstance(config, dict):
                config = {}
        except (OSError, ValueError):
            config = {}

        music = Path(str(config.get("favorite_music") or "favorite_music.mp3")).expanduser()
        if not music.is_absolute():
            music = root / music
        try:
            if not music.is_file():
                raise FileNotFoundError(music)
            if hasattr(os, "startfile"):
                os.startfile(str(music))
            else:
                webbrowser.open(music.resolve().as_uri(), new=2)
            return f"Música local iniciada: {music.name}."
        except Exception as exc:
            try:
                self.ui.write_log(f"SYS: Arquivo local indisponível; abrindo música online: {exc}")
            except Exception:
                pass

        url = str(config.get("favorite_music_url") or "https://youtu.be/pAgnJDJN4VAsi=YR0AoT9YgOMeAbUL").strip()
        if not url.startswith(("https://", "http://")):
            url = "https://youtu.be/pAgnJDJN4VAsi=YR0AoT9YgOMeAbUL"
        try:
            if webbrowser.open(url, new=2):
                return "Abri o YouTube Music / Música favorita. Selecione uma faixa para começar a tocar."
            return "Não consegui abrir o player de música neste computador."
        except Exception as exc:
            message = f"Falha ao abrir o player de música: {exc}"
            try:
                self.ui.write_log("SYS: " + message)
            except Exception:
                pass
            return message

    def _wake_state(self) -> dict:
        ready = bool(self._wake_detector and self._wake_detector.ready) or wake_is_ready()
        return {"enabled": self._wake_enabled, "awake": self._awake, "ready": ready}

    def _ensure_wake_detector(self) -> bool:
        if self._wake_detector is None:
            self._wake_detector = WakeWordDetector(
                on_detect=self._on_wake_detected,
                logger=lambda m: print(f"[Wake] {m}"),
                notify=lambda m: self.ui.write_log(f"SYS: {m}"),
            )
        if not self._wake_detector.ready:
            return self._wake_detector.start()
        return True

    def _on_wake_detected(self) -> None:
        self.wake(reason="wake word")

    def wake(self, reason: str = "wake word") -> None:
        was_background = self.is_background
        self.is_background = False

        if self._awake:
            return
        self._awake = True
        self._last_user_speech = time.monotonic()
        if not self.ui.muted:
            self.ui.set_state("LISTENING")
        print(f"[JARVIS] ACORDADO — {reason}")
        self.ui.write_log(f"SYS: Acordado — {reason}.")

        if was_background:
            def _show_ui():
                try:
                    self.ui._win.show()
                    self.ui._win.raise_()
                    self.ui._win.activateWindow()
                except Exception as e:
                    print(f"[JARVIS] Falha ao exibir janela: {e}")
            try:
                from PyQt6.QtCore import QTimer, QMetaObject, Qt
                try:
                    QMetaObject.invokeMethod(self.ui._win, "show", Qt.ConnectionType.QueuedConnection)
                    QTimer.singleShot(50, _show_ui)
                except Exception:
                    QTimer.singleShot(0, _show_ui)
            except Exception as e:
                print(f"[JARVIS] UI show agendado falhou: {e}")


    def sleep(self, reason: str = "timeout") -> None:
        if not self._awake:
            return
        self._awake = False
        self.set_speaking(False)
        self.ui.set_state("SLEEPING")
        self.ui.write_log(f"SYS: Em espera — {reason}. Diga ‘Vamos Acordar’ ou bata 2 palmas.")

    async def _run_sleep_watch(self) -> None:
        while True:
            await asyncio.sleep(5)
            if not (self._wake_enabled or self._ambient_triggers is not None) or not self._awake:
                continue
            with self._speaking_lock:
                speaking = self._is_speaking
            if speaking:
                continue
            if (time.monotonic() - self._last_user_speech) > self._wake_sleep_timeout:
                self.sleep(reason="no speech for 2 minutes")

    def _ui_wake_toggle(self, enable: bool) -> str:
        if enable:
            if not wake_is_ready():
                return "need_download"
            self._wake_enabled = True
            save_wake_word_enabled(True)
            self._ensure_wake_detector()
            self.sleep(reason="wake word enabled")
            return "enabled"
        else:
            self._wake_enabled = False
            save_wake_word_enabled(False)
            self.wake(reason="wake word disabled")
            return "disabled"

    def _ui_wake_manual(self) -> None:
        if not (self._wake_enabled or self._ambient_triggers is not None):
            return
        if self._awake:
            self.sleep(reason="you tapped sleep")
        else:
            self.wake(reason="you tapped wake")

    def _ui_wake_install(self) -> tuple[bool, str]:
        return wake_install(logger=lambda m: print(f"[Wake] {m}"),
                            notify=lambda m: self.ui.write_log(f"SYS: {m}"))

    def plugin_say(self, instruction: str) -> None:
        loop = getattr(self, "_loop", None)
        if not loop or not self.session:
            return

        async def _say():
            try:
                await self.session.send_client_content(
                    turns={"role": "user", "parts": [{"text": instruction}]},
                    turn_complete=True,
                )
            except Exception as e:
                print(f"[PluginSay] {e}")

        try:
            asyncio.run_coroutine_threadsafe(_say(), loop)
        except Exception as e:
            print(f"[PluginSay] {e}")

    def request_reconnect(self, keep_context: bool = True, reason: str = ""):
        loop = getattr(self, "_loop", None)
        ev   = self._reconnect_event
        self._reconnect_keep   = keep_context
        self._reconnect_reason = reason
        if loop and ev is not None:
            loop.call_soon_threadsafe(ev.set)

    async def _watch_reconnect(self):
        assert self._reconnect_event is not None
        await self._reconnect_event.wait()
        self._reconnect_event.clear()
        keep   = self._reconnect_keep
        reason = getattr(self, "_reconnect_reason", "") or "settings"
        self.ui.write_log(
            f"SYS: Applying {reason} — reconnecting"
            + ("..." if keep else " (starting a fresh conversation)...")
        )
        raise _ReconnectSignal(keep_context=keep)

    def _on_voice_change(self):
        
        self.request_reconnect(keep_context=False, reason="new voice")

    def _on_audio_device_change(self):
        self.request_reconnect(keep_context=True, reason="audio device")

    def _make_remote_key(self):
        if self._dashboard is None:
            self.ui.write_log(
                "SYS: Dashboard unavailable. "
                "Run: pip install fastapi \"uvicorn[standard]\" cryptography"
            )
            return None
        key    = self._dashboard.new_key()
        url    = self._dashboard.get_url()
        manual = self._dashboard.get_manual_url()
        fingerprint = self._dashboard.fingerprint() if hasattr(self._dashboard, "fingerprint") else ""
        tailnet = self._dashboard.tailnet_summary() if hasattr(self._dashboard, "tailnet_summary") else ""
        return url, key, f"{url}/auto-login?key={key}", manual, fingerprint, tailnet

    def _on_text_command(self, text: str):
        if getattr(self.ui, "locked", False):
            self.ui.write_log("SYS: Jarvis is locked — show your face or enter the PIN.")
            return
        if self._offline is not None and self._offline.active:
            self._offline.handle_text(text)
            return
        if not self._loop or not self.session:
            return
        if (self._wake_enabled or self._ambient_triggers is not None) and not self._awake:
            self.ui.write_log("SYS: Estou em espera. Diga “Olá Jarvis”, bata palmas duas vezes ou use o botão de ativação.")
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def _tail_active(self) -> bool:
        return time.monotonic() < self._tail_until

    def set_speaking(self, value: bool):
        with self._speaking_lock:
            self._is_speaking = value
        if value:
            self._tail_until = 0.0
        else:
            self._tail_until = time.monotonic() + self._out_latency + _TAIL_MARGIN
        if not value:
            self._out_level = 0.0
        if value:
            self.ui.set_state("SPEAKING")
        elif not self.ui.muted:
            self.ui.set_state("LISTENING")

    def set_push_to_talk(self, enabled: bool) -> str:
        from core.hotkey import PushToTalk

        self._ptt_enabled = bool(enabled)
        self._ptt_held = False
        if not enabled:
            if self._ptt is not None:
                self._ptt.stop()
                self._ptt = None
            return "off"

        if self._ptt is None:
            self._ptt = PushToTalk(self._on_ptt)
        scope = self._ptt.start()
        try:
            self.ui.write_log(
                f"SYS: Push-to-talk on — hold {self._ptt.label}"
                + ("." if scope == "global"
                   else " (works while this window is focused)."))
        except Exception:
            pass
        return scope

    def _on_ptt(self, held: bool) -> None:
        self._ptt_held = held
        if held:
            if (self._wake_enabled or self._ambient_triggers is not None) and not self._awake:
                self._awake = True
                self._last_user_speech = time.monotonic()
        try:
            self.ui.set_state("LISTENING" if held else "SLEEPING")
        except Exception:
            pass

    def interrupt(self) -> None:
        self._interrupted = True
        q = self.audio_in_queue
        if q:
            drained = 0
            while True:
                try:
                    q.get_nowait()
                    drained += 1
                except Exception:
                    break
            if drained:
                print(f"[JARVIS] ✋ Interrupted — {drained} audio chunks discarded")
        self.set_speaking(False)
        self._visemes.reset()
        self._play_cursor = 0.0
        if self._turn_done_event:
            self._turn_done_event.clear()
        self.ui.write_log("SYS: Interrupted — listening...")

    def speak(self, text: str):
        if not self._loop or not self.session:
            return
        asyncio.run_coroutine_threadsafe(
            self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": text}]},
                turn_complete=True
            ),
            self._loop
        )

    def speak_error(self, tool_name: str, error: str):
        short = str(error)[:120]
        self.ui.write_log(f"ERR: {tool_name} — {short}")
        self.speak(f"Sir, {tool_name} encountered an error. {short}")

    def _build_config(self) -> types.LiveConnectConfig:
        from datetime import datetime

        try:
            _cfg = json.loads(open(API_CONFIG_PATH, encoding="utf-8").read())
            self._asst_name = (_cfg.get("assistant_name") or "JARVIS").strip()
            _user_name = (_cfg.get("user_name") or "").strip()
        except Exception:
            self._asst_name = "JARVIS"
            _user_name = ""

        memory     = load_memory()
        mem_str    = format_memory_for_prompt(memory)
        sys_prompt = _load_system_prompt()

        now      = datetime.now()
        time_str = now.strftime("%A, %B %d, %Y — %I:%M %p")
        time_ctx = (
            f"[CURRENT DATE & TIME]\n"
            f"Right now it is: {time_str}\n"
            f"Use this to calculate exact times for reminders.\n\n"
        )

        _addr = (f"ADDRESS: Always call the user '{_user_name}'."
                 if _user_name
                 else 'ADDRESS: Address the user with the ordinary respectful form '
                      'for a superior in the language you are currently speaking — '
                      '"sir" in English, its everyday equivalent in any other '
                      'language. Never an archaic or aristocratic form, and never '
                      'the form from a different language than the one you are '
                      'speaking in this sentence.')
        identity_ctx = (
            f"[IDENTITY]\n"
            f"Your name is {self._asst_name}. "
            f"Always refer to yourself as {self._asst_name}.\n"
            f"{_addr}\n\n"
        )

        _all_decls = (TOOL_DECLARATIONS
                      + self._action_registry.get_tool_declarations()
                      + self._plugin_registry.get_tool_declarations())
        _names = {(d.get("name") if isinstance(d, dict) else getattr(d, "name", ""))
                  for d in _all_decls}
        sys_prompt = _render_prompt(sys_prompt, {
            "assistant_name": self._asst_name,
            "platform": f"{_platform.system()} {_platform.release()}".strip(),
            "capabilities": _describe_tools(_all_decls),
            "limits": _describe_limits(
                has_vision="screen_process" in _names,
                has_mic=True,
            ),
        })

        parts = [time_ctx, identity_ctx]
        if mem_str:
            parts.append(mem_str)
        parts.append(sys_prompt)

        cfg = dict(
            response_modalities=["AUDIO"],
            output_audio_transcription={},
            input_audio_transcription={},
            system_instruction="\n".join(parts),
            tools=[{"function_declarations": _all_decls}],
            session_resumption=types.SessionResumptionConfig(
                handle=self._resume_handle
            ),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow(),
            ),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=get_voice()
                    )
                )
            ),
        )
        if self._enhanced_live:
            if get_proactive_audio_enabled():
                cfg["proactivity"] = types.ProactivityConfig(proactive_audio=True)

        if self._tuned_live:
            cfg.update(self._tuning_config())

        return types.LiveConnectConfig(**cfg)

    def _tuning_config(self) -> dict:
        out: dict = {}

        turn = get_turn_tuning()
        if turn.get("enabled", True):
            detect = types.AutomaticActivityDetection(
                silence_duration_ms=turn["silence_ms"],
                prefix_padding_ms=turn["prefix_ms"],
            )
            if turn["end_sensitivity"] == "high":
                detect.end_of_speech_sensitivity = types.EndSensitivity.END_SENSITIVITY_HIGH
            elif turn["end_sensitivity"] == "low":
                detect.end_of_speech_sensitivity = types.EndSensitivity.END_SENSITIVITY_LOW
            if turn["start_sensitivity"] == "high":
                detect.start_of_speech_sensitivity = types.StartSensitivity.START_SENSITIVITY_HIGH
            elif turn["start_sensitivity"] == "low":
                detect.start_of_speech_sensitivity = types.StartSensitivity.START_SENSITIVITY_LOW
            out["realtime_input_config"] = types.RealtimeInputConfig(
                automatic_activity_detection=detect)

        res = get_media_resolution()
        if res != "default":
            out["media_resolution"] = {
                "low":    types.MediaResolution.MEDIA_RESOLUTION_LOW,
                "medium": types.MediaResolution.MEDIA_RESOLUTION_MEDIUM,
                "high":   types.MediaResolution.MEDIA_RESOLUTION_HIGH,
            }[res]

        if get_thinking_enabled():
            out["thinking_config"] = types.ThinkingConfig(thinking_budget=-1)

        return out

    async def _execute_tool(self, fc) -> types.FunctionResponse:
        name = fc.name
        args = dict(fc.args or {})

        if getattr(self.ui, "locked", False):
            return types.FunctionResponse(id=fc.id, name=name, response={
                "result": "Jarvis is locked. Tell the user to show their face to the camera or enter the PIN."})

        print(f"[JARVIS] 🔧 {name}  {args}")
        self.ui.set_state("THINKING")

        if name == "save_memory":
            category = args.get("category", "notes")
            key      = args.get("key", "")
            value    = args.get("value", "")
            if key and value:
                update_memory({category: {key: {"value": value}}})
                print(f"[Memory] 💾 save_memory: {category}/{key} = {value}")
            if not self.ui.muted:
                self.ui.set_state("LISTENING")
            return types.FunctionResponse(
                id=fc.id, name=name,
                response={"result": "ok", "silent": True}
            )

        loop   = asyncio.get_event_loop()
        result = "Done."

        try:
            if name == "recall_memory":
                result = search_memory(args.get("query", ""), limit=8)

            elif name == "undo":
                if str(args.get("action", "")).lower().strip() == "list":
                    items = undo_stack.history()
                    result = ("Things I can undo, most recent first:\n"
                              + "\n".join(f"{i+1}. {t}" for i, t in enumerate(items))
                              ) if items else "I have not changed anything I can undo yet."
                else:
                    result = await loop.run_in_executor(None, undo_stack.undo_last)

            elif name == "screen_process":
                import time as _t_mod
                _now = _t_mod.monotonic()
                _cooldown = 4.0
                if self._vision_busy or (_now - self._vision_last_time) < _cooldown:
                    _wait = max(0, _cooldown - (_now - self._vision_last_time))
                    print(f"[Vision] ⏳ Cooldown active ({_wait:.1f}s remaining) — ignoring duplicate call")
                    result = "Vision is still processing the previous request. I will not call this again."
                else:
                    self._vision_busy      = True
                    self._vision_last_time = _now
                    angle     = args.get("angle", "screen").lower()
                    user_text = args.get("text", "What do you see?")
                    if angle == "camera":
                        img_b, mime_t = await self._grab_camera(loop)
                        self._vision_cam_active = True
                        print(f"[Vision] 📷 Camera: {len(img_b):,} bytes")
                        _stall = "camera"
                    else:
                        img_b, mime_t = await loop.run_in_executor(None, _capture_screen)
                        print(f"[Vision] 🖥️  Screen: {len(img_b):,} bytes")
                        _stall = "screen"
                    self._pending_vision = (img_b, mime_t, user_text, angle)
                    result = (
                        f"[VISION_ACTIVE] {_stall.capitalize()} captured and attached to this "
                        f"same exchange. Do not acknowledge and do not answer yet — the image "
                        f"is arriving with this result. Reply once, from what you actually see "
                        f"in it."
                    )

            elif name == "open_camera":
                self.ui.start_camera_stream()
                if args.get("fullscreen"):
                    self.ui.camera_fullscreen(True)
                result = "Camera is open and will stay open until the user asks to close it."

            elif name == "camera_fullscreen":
                on = args.get("on", True)
                on = on if isinstance(on, bool) else str(on).lower() not in ("false", "0", "no", "off")
                self.ui.camera_fullscreen(on)
                result = "Camera is now full screen." if on else "Camera is back to the small panel."

            elif name == "close_camera":
                self.ui.stop_camera_stream()
                result = "Camera closed."

            elif name == "system_status":
                r = await loop.run_in_executor(None, get_system_status)
                result = str(r)

            elif name == "manage_monitor":
                action = args.get("action", "").lower().strip()
                topic  = args.get("topic", "").strip()
                if action == "add" and topic:
                    result = await asyncio.to_thread(add_monitor, topic)
                elif action == "remove" and topic:
                    result = await asyncio.to_thread(remove_monitor, topic)
                elif action == "list":
                    topics = await asyncio.to_thread(list_monitors)
                    result = ("Monitoring: " + ", ".join(topics)) if topics else "No topics are being monitored."
                else:
                    result = "Specify action (add/remove/list) and a topic."

            elif name == "shutdown_jarvis":
                self.ui.write_log("SYS: Shutdown requested.")
                async def _do_shutdown():
                    await self._save_session_summary()
                    if self.session:
                        try:
                            await self.session.send_client_content(
                                turns={"role": "user", "parts": [{"text": "Say a brief natural goodbye to the user."}]},
                                turn_complete=True,
                            )
                        except Exception:
                            pass
                    await asyncio.sleep(1.5)
                    self.stop()
                    self.ui.quit_app()
                asyncio.create_task(_do_shutdown())

            elif self._action_registry.has(name):
                if name == "file_processor" and not args.get("file_path") and self.ui.current_file:
                    args["file_path"] = self.ui.current_file
                if name == "finance_tracker" and not args.get("image_path") and self.ui.current_file:
                    args["image_path"] = self.ui.current_file
                _ctx = {"player": self.ui, "speak": self.speak,
                        "response": None, "session_memory": None}
                r = await loop.run_in_executor(None, lambda: self._action_registry.run(name, args, _ctx))
                result = r or "Done."
                if (name == "web_search" and r
                        and not r.startswith("No results")
                        and not r.startswith("Search failed")):
                    _mode  = args.get("mode", "search")
                    _query = args.get("query") or ", ".join(args.get("items", []))
                    _label = f"{_mode.upper()} — {_query[:38]}" if _query else _mode.upper()
                    self.ui.show_content(_label, r)

            else:
                if self._plugin_registry.has(name):
                    r = await loop.run_in_executor(
                        None,
                        lambda: self._plugin_registry.run(name, args, player=self.ui, session_memory=None)
                    )
                    result = r or "Done."
                else:
                    result = f"Unknown tool: {name}"

        except Exception as e:
            result = f"Tool '{name}' failed: {e}"
            traceback.print_exc()
            self.speak_error(name, e)

        if not self.ui.muted:
            self.ui.set_state("LISTENING")

        print(f"[JARVIS] 📤 {name} → {str(result)[:80]}")

        _sched = (self._action_registry.scheduling(name)
                  or self._plugin_registry.scheduling(name))
        _extra = {"scheduling": _sched} if _sched else {}
        return types.FunctionResponse(
            id=fc.id, name=name,
            response={"result": result},
            **_extra
        )

    async def _send_realtime(self):
        while True:
            msg = await self.out_queue.get()
            await self.session.send_realtime_input(
                audio=types.Blob(
                    data=msg["data"],
                    mime_type=msg.get("mime_type", "audio/pcm"),
                )
            )
    async def _listen_audio(self):
            print("[JARVIS] 🎤 Mic started — alimentando detector de palmas")
            loop = asyncio.get_event_loop()

            def callback(indata, frames, time_info, status):
                if self._ambient_triggers is not None:
                    self._ambient_triggers.feed(indata)
                
                waiting_for_activation = not self._awake and (
                    self._wake_enabled or self._ambient_triggers is not None
                )
                if waiting_for_activation:
                    if self._clap_verifier.verify(indata):
                        loop.call_soon_threadsafe(self._on_ambient_activation, "palma customizada (.mp3)")
                        return

                    det = self._wake_detector
                    if self._wake_enabled and det is not None:
                        det.feed(indata)
                    return

                with self._speaking_lock:
                    jarvis_speaking = self._is_speaking

                if jarvis_speaking:
                    return

                if self._tail_active():
                    try:
                        if not self._echo.is_user_speech(
                                indata, SEND_SAMPLE_RATE, _pcm_level(indata)):
                            return
                        self._tail_until = 0.0
                    except Exception:
                        return
                elif self._echo._hist:
                    self._echo.reset()

                if self._ptt_enabled and not self._ptt_held:
                    return

                if not self.ui.muted and not self._phone_active:
                    data = indata.tobytes()
                    loop.call_soon_threadsafe(
                        self.out_queue.put_nowait,
                        {"data": data, "mime_type": "audio/pcm"}
                    )
                    try:
                        self.ui.set_audio_level(_pcm_level(indata))
                    except Exception:
                        pass

            try:
                def _open_mic(dev):
                    return sd.InputStream(
                        samplerate=SEND_SAMPLE_RATE,
                        channels=CHANNELS,
                        dtype="int16",
                        blocksize=CHUNK_SIZE,
                        device=dev,
                        callback=callback,
                    )

                _mic_name = get_input_device()
                _mic_dev  = audio_devices.resolve(_mic_name, "input")
                if _mic_dev is not None:
                    print("[JARVIS] 🎤 Custom input device selected")
                try:
                    _mic_stream = _open_mic(_mic_dev)
                except Exception as _e:
                    if _mic_dev is None:
                        raise
                    print("[JARVIS] ⚠️  Selected mic failed to open — using default")
                    self.ui.write_log(
                        "SYS: Selected microphone unavailable — using system default."
                    )
                    _mic_stream = _open_mic(None)

                with _mic_stream:
                    print("[JARVIS] 🎤 Mic stream open — bate 2 palmas ou pressione Ctrl+Shift+J")
                    while True:
                        await asyncio.sleep(0.1)  # <-- ESTA LINHA FICA AQUI (fora do callback, dentro do async def)
            except Exception as e:
                print(f"[JARVIS] ❌ Mic: {e}")
                raise
    def _offline_mode(self):
            if self._offline is None:
                from core.offline import OfflineMode
                self._offline = OfflineMode(
                    ui=self.ui, run_tool=self._offline_run_tool,
                    asst_name=lambda: self._asst_name,
                    need_name=lambda: self._wake_enabled)
            return self._offline
    def _offline_run_tool(self, name: str, args: dict, say) -> str:
            if name == "system_status":
                return str(get_system_status())
            if self._action_registry.has(name):
                ctx = {"player": self.ui, "speak": say, "response": None, "session_memory": None}
                return self._action_registry.run(name, args, ctx) or "Done."
            return f"Unknown tool: {name}"
    async def _ensure_network(self):
            from core import offline as off
            if not off.auto_enabled():
                return
            loop = asyncio.get_running_loop()
            forced = self._net_fail >= 3                       
            ms = None if forced else await loop.run_in_executor(None, off.probe)
            if off.good(ms):
                return
            om = self._offline_mode()
            om.start()
            t0 = time.monotonic()
            ok_in_a_row = 0
            try:
                while not self._shutdown_event.is_set():
                    await asyncio.sleep(6)
                    if forced and time.monotonic() - t0 < 30:
                        continue
                    ms = await loop.run_in_executor(None, off.probe)
                    ok_in_a_row = ok_in_a_row + 1 if off.good(ms) else 0
                    if ok_in_a_row >= 2:                       
                        break
            finally:
                om.stop(back_online=not self._shutdown_event.is_set())
                self._net_fail = 0
    async def _watch_link(self):
            from core import offline as off
            loop = asyncio.get_running_loop()
            strikes = 0
            while True:
                await asyncio.sleep(8)
                if not off.auto_enabled():
                    continue
                ms = await loop.run_in_executor(None, off.probe)
                strikes = 0 if off.good(ms) else strikes + 1
                if strikes >= 3:
                    raise off.LinkDown("link too poor")
    async def _grab_camera(self, loop) -> tuple[bytes, str]:
            fresh = not self.ui.camera_is_open()
            self.ui.start_camera_stream()
            if fresh:
                await asyncio.sleep(0.7)                  
            for _ in range(40):
                data = await loop.run_in_executor(None, self.ui.grab_camera_jpeg)
                if data:
                    return data, "image/jpeg"
                await asyncio.sleep(0.1)
            return await loop.run_in_executor(None, _capture_camera)
    async def _flush_pending_vision(self) -> bool:
            if not (self._pending_vision and self.session):
                return False

            import base64 as _b64
            img_b, mime_t, question, angle = self._pending_vision
            self._pending_vision = None
            b64 = _b64.b64encode(img_b).decode("ascii")
            print(f"[Vision] 📤 {len(img_b):,} bytes (angle={angle}) → main session")

            src = ("[IMAGE SOURCE: WEBCAM]" if angle == "camera"
                   else "[IMAGE SOURCE: SCREEN CAPTURE]")
            hint = ""
            if angle == "camera":
                hint = ("\n[If the picture shows a board, paper or notebook with a handwritten or printed task "
                        "(maths, physics, code, a question), read it carefully and, when the user asks, solve it: "
                        "say the key steps briefly and the final answer, in the user's language. If something is "
                        "unreadable, say which part and ask to rewrite it larger.]")
            await self.session.send_client_content(
                turns={"role": "user", "parts": [
                    {"inline_data": {"mime_type": mime_t, "data": b64}},
                    {"text": f"{src}{hint}\n\n{question}"},
                ]},
                turn_complete=True,
            )

            if self._vision_cam_active:
                self._vision_cam_active    = False
                self._vision_close_pending = True
            else:
                self._vision_busy = False
            return True
    async def _receive_audio(self):
            print("[JARVIS] 👂 Recv started")
            out_buf, in_buf = [], []

            try:
                while True:
                    async for response in self.session.receive():

                        _sru = getattr(response, "session_resumption_update", None)
                        if _sru is not None:
                            if getattr(_sru, "resumable", False) and getattr(_sru, "new_handle", None):
                                if self._resume_handle is None:
                                    print("[JARVIS] 🔗 Session resumption armed")
                                self._resume_handle = _sru.new_handle

                        if response.data:
                            if self._interrupted:
                                pass
                            else:
                                if self._turn_done_event and self._turn_done_event.is_set():
                                    self._turn_done_event.clear()
                                _audio_data = response.data
                                _SLICE = 2400
                                for _i in range(0, len(_audio_data), _SLICE):
                                    self.audio_in_queue.put_nowait(_audio_data[_i : _i + _SLICE])

                        if response.server_content:
                            sc = response.server_content

                            if sc.output_transcription and sc.output_transcription.text:
                                txt = _clean_transcript(sc.output_transcription.text)
                                if txt and not _is_repeat_chunk(txt, out_buf):
                                    out_buf.append(txt)
                                    self._visemes.feed_text(txt)

                            if sc.input_transcription and sc.input_transcription.text:
                                txt = _clean_transcript(sc.input_transcription.text)
                                if txt:
                                    in_buf.append(txt)
                                    self._last_user_speech = time.monotonic()

                            if sc.turn_complete:
                                if self._turn_done_event:
                                    self._turn_done_event.set()

                                if self._interrupted:
                                    self._interrupted = False
                                    in_buf  = []
                                    out_buf = []
                                    self._visemes.reset()
                                    continue

                                full_in = " ".join(in_buf).strip()
                                if full_in:
                                    self._last_out_logged = ""
                                    self.ui.write_log(f"You: {full_in}")
                                    self._session_log.append(f"User: {full_in}")
                                    if self._dashboard:
                                        asyncio.create_task(self._dashboard.broadcast({
                                            "type": "log", "speaker": "user",
                                            "text": full_in,
                                            "ts": datetime.now().isoformat(),
                                        }))
                                in_buf = []

                                full_out = " ".join(out_buf).strip()
                                if full_out and len(full_out) >= _REPEAT_MIN and self._last_out_logged:
                                    if full_out in self._last_out_logged:
                                        full_out = ""
                                if full_out:
                                    self._last_out_logged = full_out
                                    self.ui.write_log(f"{self._asst_name}: {full_out}")
                                    self._session_log.append(f"{self._asst_name}: {full_out}")
                                    if self._dashboard:
                                        asyncio.create_task(self._dashboard.broadcast({
                                            "type": "log", "speaker": "jarvis",
                                            "text": full_out,
                                            "ts": datetime.now().isoformat(),
                                        }))
                                out_buf = []

                                if self._vision_close_pending:
                                    self._vision_close_pending = False   
                                    self._vision_busy = False            

                        if response.tool_call:
                            fn_responses = []
                            for fc in response.tool_call.function_calls:
                                print(f"[JARVIS] 📞 {fc.name}")
                                fr = await self._execute_tool(fc)
                                fn_responses.append(fr)
                            await self.session.send_tool_response(
                                function_responses=fn_responses
                            )
                            await self._flush_pending_vision()
            except Exception as e:
                from core import offline as _off
                if not _off.is_network_error(e):               
                    print(f"[JARVIS] ❌ Recv: {e}")
                    traceback.print_exc()
                raise
    async def _play_audio(self):
            print("[JARVIS] 🔊 Play started")

            _spk_name = get_output_device()
            _spk_dev  = audio_devices.resolve(_spk_name, "output")
            if _spk_dev is not None:
                print("[JARVIS] 🔊 Custom output device selected")

            def _open_spk(dev):
                st = sd.RawOutputStream(
                    samplerate=RECEIVE_SAMPLE_RATE,
                    channels=CHANNELS,
                    dtype="int16",
                    blocksize=CHUNK_SIZE,
                    device=dev,
                )
                st.start()
                return st

            try:
                stream = _open_spk(_spk_dev)
            except Exception as _e:
                if _spk_dev is None:
                    raise
                print("[JARVIS] ⚠️  Selected output device failed to open — using default")
                self.ui.write_log("SYS: Selected speaker unavailable — using system default.")
                stream = _open_spk(None)

            try:
                lat = float(getattr(stream, "latency", 0.0) or 0.0)
                if 0.0 < lat < 1.0:
                    self._out_latency = lat
                print(f"[JARVIS] 🔊 Output latency {self._out_latency*1000:.0f} ms "
                      f"→ echo tail {(self._out_latency + _TAIL_MARGIN)*1000:.0f} ms")
            except Exception:
                pass

            try:
                while True:
                    try:
                        chunk = await asyncio.wait_for(
                            self.audio_in_queue.get(),
                            timeout=0.1
                        )
                    except asyncio.TimeoutError:
                        if (
                            self._turn_done_event
                            and self._turn_done_event.is_set()
                            and self.audio_in_queue.empty()
                        ):
                            self.set_speaking(False)
                            self._turn_done_event.clear()
                        continue

                    self.set_speaking(True)

                    batch = bytearray(chunk)
                    while len(batch) < 9600:
                        try:
                            batch.extend(self.audio_in_queue.get_nowait())
                        except asyncio.QueueEmpty:
                            break

                    try:
                        pcm = np.frombuffer(bytes(batch), dtype=np.int16)
                        hop = _VIS_HOP / RECEIVE_SAMPLE_RATE
                        frames = _pcm_visemes(pcm, sr=RECEIVE_SAMPLE_RATE)
                        now = time.time()
                        horizon = self._out_latency + _CURSOR_SLACK
                        if not (now <= self._play_cursor <= now + horizon):
                            self._play_cursor = now + _FIRST_SOUND
                        at = self._play_cursor
                        self._play_cursor += pcm.size / RECEIVE_SAMPLE_RATE
                        if frames:
                            frames = self._visemes.frames(frames, hop)
                            self.ui.push_visemes(frames, hop, at)
                            self._out_level = max(f[0] for f in frames)
                            self._echo.note_output(pcm, RECEIVE_SAMPLE_RATE,
                                                   self._out_level)
                        else:
                            lvl = _pcm_level(pcm)
                            self.ui.set_audio_level(lvl)
                            self._out_level = lvl
                            self._echo.note_output(pcm, RECEIVE_SAMPLE_RATE, lvl)
                    except Exception:
                        pass

                    try:
                        await asyncio.to_thread(stream.write, bytes(batch))
                    except (RuntimeError, asyncio.CancelledError):
                        break
            except Exception as e:
                print(f"[JARVIS] ❌ Play: {e}")
                raise
            finally:
                self.set_speaking(False)
                stream.stop()
                stream.close()
    async def _send_startup_briefing(self) -> None:
            memory   = load_memory()
            identity = memory.get("identity", {})

            def _val(k: str) -> str:
                e = identity.get(k, {})
                return (e.get("value", "") if isinstance(e, dict) else str(e)).strip()

            lang = _val("language")
            name = _val("name")
            time_str = datetime.now().strftime("%H:%M")

            loop = asyncio.get_event_loop()
            news_future = loop.run_in_executor(None, _fetch_news_sync, "top world news today")

            await asyncio.sleep(0.3)
            if not self.session:
                return

            lang_clause = (f" Speak this greeting in {lang}, then follow the "
                           f"user's own language from their first reply onward."
                           if lang else "")
            name_clause = f" Address the user as {name}." if name else ""

            last = await asyncio.to_thread(pop_last_session)
            session_clause = ""
            if last:
                try:
                    _delta = (datetime.now() - datetime.strptime(last["date"], "%Y-%m-%d")).days
                    _when  = "earlier today" if _delta == 0 else ("yesterday" if _delta == 1 else f"{_delta} days ago")
                except Exception:
                    _when = "last time"
                session_clause = (
                    f" Also briefly and naturally mention that {_when}: {last['summary']}"
                )

            p1 = (
                f"Greet the user warmly, mention it is {time_str}, and say you are fetching today's news now.{session_clause} "
                f"Keep it to 2 short sentences max. Do not call any tools.{lang_clause}{name_clause}"
            )

            if self._turn_done_event:
                self._turn_done_event.clear()

            await self.session.send_client_content(
                turns={"role": "user", "parts": [{"text": p1}]},
                turn_complete=True,
            )
            print("[JARVIS] Briefing phase 1 (greeting) sent.")

            async def _deliver_news():
                try:
                    lang_str = (f" Speak in {lang} unless the user has since "
                                f"spoken another language, in which case use theirs."
                                if lang else "")

                    news_done   = asyncio.wrap_future(news_future)
                    turn_waited = False
                    if self._turn_done_event:
                        try:
                            await asyncio.wait_for(self._turn_done_event.wait(), timeout=6.0)
                            turn_waited = True
                        except asyncio.TimeoutError:
                            pass

                    if turn_waited:
                        await asyncio.sleep(0.8)
                    else:
                        await asyncio.sleep(1.0)

                    try:
                        news_text = await asyncio.wait_for(news_done, timeout=8.0)
                    except Exception as e:
                        self.ui.write_log(f"SYS: News fetch timed out/failed: {e!r}")
                        news_text = ""

                    if not self.session:
                        return

                    failed = (not news_text) or news_text.startswith(
                        ("No news found", "Search failed", "Please provide")
                    )
                    if not failed:
                        self.ui.show_content("NEWS — top world news today", news_text)

                        p2 = (
                            f"[BRIEFING] Here are today's top news headlines:\n{news_text}\n\n"
                            "Pick ONE headline, summarise it in one sentence, then say the full list "
                            f"is displayed on screen. Do not call any tools.{lang_str}"
                        )
                    else:
                        self.ui.write_log(
                            f"SYS: News unavailable — backend returned: {news_text[:120]!r}"
                        )
                        p2 = (
                            "News headlines could not be fetched right now. "
                            f"Let the user know briefly.{lang_str}"
                        )

                    await self.session.send_client_content(
                        turns={"role": "user", "parts": [{"text": p2}]},
                        turn_complete=True,
                    )
                    print("[JARVIS] Briefing phase 2 (news) sent.")
                except Exception as e:
                    print(f"[Briefing] Phase 2 error: {e}")
                    print(f"[JARVIS] Briefing phase 2 failed: {e}")
                    self.ui.write_log("SYS: Could not fetch the news for the briefing.")

            asyncio.create_task(_deliver_news())
    async def _save_session_summary(self) -> None:
            log = self._session_log
            if len(log) < 3:
                return
            self._session_log = []

            memory = load_memory()
            lang_entry = memory.get("identity", {}).get("language", {})
            lang = (lang_entry.get("value", "") if isinstance(lang_entry, dict) else str(lang_entry)).strip()
            lang = lang or "English"

            convo = "\n".join(log[-40:])
            prompt = (
                f"Summarize this conversation in 1-2 sentences in {lang}. "
                "Focus on what the user accomplished or discussed. "
                "Output ONLY the summary text, nothing else:\n\n" + convo
            )
            try:
                from core import gemini
                summary = await asyncio.to_thread(
                    gemini.text, prompt, gemini.SMART, None, 30_000,
                )
                if summary:
                    save_session_summary(summary, lang)
            except Exception as e:
                print(f"[Memory] ⚠️ Session summary failed: {e}")
    async def _run_system_monitor(self) -> None:
            while True:
                await asyncio.sleep(10)
                alert = await asyncio.to_thread(self._sys_monitor.check)
                if not alert or not self.session or not self._awake:
                    continue
                with self._speaking_lock:
                    speaking = self._is_speaking
                if speaking or (time.monotonic() - self._last_user_speech) < 10:
                    continue
                try:
                    await self.session.send_client_content(
                        turns={"role": "user", "parts": [{"text": alert}]},
                        turn_complete=True,
                    )
                except Exception as e:
                    print(f"[Monitor] ⚠️ Could not send alert: {e}")
    async def _run_background_monitor(self) -> None:
            await asyncio.sleep(300)
            while True:
                if self.session and self._awake:
                    with self._speaking_lock:
                        speaking = self._is_speaking
                    recent_speech = (time.monotonic() - self._last_user_speech) < 30
                    if not speaking and not recent_speech:
                        try:
                            alerts = await asyncio.to_thread(monitor_check_all)
                            memory = load_memory()
                            lang_e = memory.get("identity", {}).get("language", {})
                            lang   = (lang_e.get("value", "") if isinstance(lang_e, dict) else str(lang_e)).strip() or "English"
                            for alert in alerts:
                                msg = (
                                    f"{alert}\n\n"
                                    f"Inform the user about this development naturally in {lang}. "
                                    "One brief sentence only."
                                )
                                await self.session.send_client_content(
                                    turns={"role": "user", "parts": [{"text": msg}]},
                                    turn_complete=True,
                                )
                                print("[JARVIS] Monitor alert sent.")
                                await asyncio.sleep(6)
                        except Exception as e:
                            print(f"[Monitor] ⚠️ Background check error: {e}")
                await asyncio.sleep(1800)
    async def _run_proactive_mode(self) -> None:
            while True:
                await asyncio.sleep(60)

                if not self.session or not self._awake:
                    continue

                with self._speaking_lock:
                    speaking = self._is_speaking
                if speaking:
                    continue

                if not self._proactive.should_trigger(self._last_user_speech):
                    continue

                self._proactive.mark_triggered()

                try:
                    memory       = await asyncio.to_thread(load_memory)
                    monitors     = await asyncio.to_thread(list_monitors)
                    recent_turns = self._session_log[-8:] if self._session_log else []
                    prompt = self._proactive.build_prompt(
                        memory       = memory,
                        monitors     = monitors or None,
                        recent_turns = recent_turns or None,
                    )
                    await self.session.send_client_content(
                        turns={"role": "user", "parts": [{"text": prompt}]},
                        turn_complete=True,
                    )
                    print("[JARVIS] Proactive check-in.")
                except Exception as e:
                    print(f"[Proactive] ⚠️ {e}")
    async def _relay_phone_audio(self) -> None:
            q = self._dashboard._phone_audio_queue
            while True:
                try:
                    chunk = await asyncio.wait_for(q.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    self._phone_active = False
                    continue
                self._phone_active = True
                with self._speaking_lock:
                    speaking = self._is_speaking
                if not speaking and not self.ui.muted:
                    try:
                        self.out_queue.put_nowait(chunk)
                    except asyncio.QueueFull:
                        pass
    def _on_phone_connected(self, client_ip: str | None = None) -> None:
            self.ui.write_log("SYS: Phone connected via Remote Dashboard.")
            try:
                self.ui.notify_phone_connected()
            except Exception:
                pass

    def _on_phone_ui_command(self, action: str, value: str) -> None:
            def work():
                try:
                    if action == "disconnect_all":
                        if not self._dashboard:
                            self.ui.write_log("[Telefone] O painel remoto não está ativo.")
                            return
                        count = self._dashboard.disconnect_devices_sync()
                        self.ui.write_log(
                            f"[Telefone] Pareamentos revogados; {count} conexão(ões) encerrada(s)."
                        )
                        return
                    from actions.phone_control import run
                    self.ui.write_log(f"[Telefone] {run(action, value)}")
                except Exception as e:
                    self.ui.write_log(f"[Phone] {action} failed: {e}")
            threading.Thread(target=work, daemon=True).start()
    async def _process_dashboard_commands(self) -> None:
            while True:
                try:
                    text = await asyncio.wait_for(
                        self._dashboard._command_queue.get(), timeout=0.5
                    )
                    if not text:
                        continue
                    if isinstance(text, str) and text.startswith("[phone_result]"):
                        result = text[len("[phone_result]"):].strip()
                        self.ui.write_log(f"[Telefone] {result}")
                        if self._dashboard:
                            await self._dashboard.broadcast({"type": "phone_action_result", "text": result})
                        continue
                    if getattr(self.ui, "locked", False):
                        self.ui.write_log("SYS: Remote command ignored — Jarvis is locked.")
                        await self._dashboard.broadcast({
                            "type": "reply", "text": "O Jarvis está bloqueado. Desbloqueie-o no PC para continuar."
                        })
                        continue
                    if isinstance(text, str) and text.strip().casefold() == "tocar minha música favorita":
                        try:
                            result = await asyncio.get_running_loop().run_in_executor(None, self._play_favorite_music)
                            await self._dashboard.broadcast({"type": "reply", "text": result})
                        except Exception as exc:
                            await self._dashboard.broadcast({"type": "reply", "text": f"Falha ao tocar a música: {exc}"})
                        continue
                    if isinstance(text, str) and text.strip().upper().startswith("[PC_CONTROL]"):
                        cmd = text.split("]", 1)[-1].strip()
                        from core import pc_remote
                        result = await asyncio.get_running_loop().run_in_executor(None, pc_remote.run, cmd)
                        self.ui.write_log(f"[Phone] {result}")
                        try:
                            await self._dashboard.broadcast({"type": "sys", "text": result})
                        except Exception:
                            pass
                        continue
                    for _ in range(80):
                        if self.session:
                            break
                        await asyncio.sleep(0.1)
                    if self.session:
                        if (self._wake_enabled or self._ambient_triggers is not None) and not self._awake:
                            self.wake(reason="comando remoto")
                        await self.session.send_client_content(
                            turns={"role": "user", "parts": [{"text": text}]},
                            turn_complete=True,
                        )
                        self.ui.write_log(f"[Web]: {text}")
                    else:
                        await self._dashboard.broadcast({
                            "type": "reply",
                            "text": "O Jarvis ainda está conectando ao serviço de IA. Tente novamente em instantes."
                        })
                except asyncio.TimeoutError:
                    pass
                except Exception as e:
                    print(f"[Dashboard] Command error: {e}")
                    await asyncio.sleep(0.5)
    def stop(self):
            if self._ambient_triggers is not None:
                self._ambient_triggers.stop()
            self._shutdown_event.set()
            if self._pc_audio_capture is not None:
                try:
                    self._pc_audio_capture.stop()
                    self._pc_audio_capture.close()
                except Exception:
                    pass
                self._pc_audio_capture = None
            loop=self._loop; task=self._run_task
            if loop is not None and task is not None and not task.done() and not loop.is_closed():
                try: loop.call_soon_threadsafe(task.cancel)
                except RuntimeError: pass
    async def run(self):
            self._loop = asyncio.get_running_loop()
            self._run_task = asyncio.current_task()
            self._reconnect_event = asyncio.Event()
        
            # Música favorita NÃO inicia automaticamente (só sob comando explícito).

            from core import offline as _off
            _off.quiet_network_logs()
            _default_exc_handler = self._loop.get_exception_handler()

            def _quiet_loop_errors(lp, ctx):                    
                exc = ctx.get("exception")
                if exc is not None and _off.is_network_error(exc):
                    return
                if _default_exc_handler:
                    _default_exc_handler(lp, ctx)
                else:
                    lp.default_exception_handler(ctx)
            self._loop.set_exception_handler(_quiet_loop_errors)

            confirm_gate.bind(
                show = self.ui.show_confirm,
                hide = self.ui.hide_confirm,
                log  = self.ui.write_log,
            )
            set_trim_notifier(self.ui.write_log)

            try:                                                 
                from core import nudges as _nudges
                from memory.config_manager import load_api_keys as _load_keys
                _nudges.ENGINE = _nudges.Nudges(
                    notify=self.ui.notify,
                    speak=self.speak,
                    busy=lambda: bool(self._is_speaking),
                    cfg_fn=lambda: (_load_keys() or {}).get("nudges"),
                    state_path=BASE_DIR / "memory" / "nudges_state.json")
                _nudges.ENGINE.start()
            except Exception as _e:                              
                print(f"[JARVIS] nudges: {_e}")

            audio_devices.configure(SEND_SAMPLE_RATE, RECEIVE_SAMPLE_RATE)

            audio_devices.prefetch()

            try:
                from dashboard.server import DashboardServer, get_active_dashboard
                import dashboard.server as _dash_mod
                self._dashboard = DashboardServer()
                self._dashboard.set_connect_callback(self._on_phone_connected)
                self._dashboard.set_control_callback(self.ui.request_remote_control)
                self._dashboard.set_theme_callback(self.ui._win.request_pwa_theme)
                self.ui.on_remote_state_update = self._dashboard.update_ui_state
                self._dashboard.set_phone_event_callback(self.ui.phone_event)
                self.ui.on_phone_command = self._on_phone_ui_command
                self.ui.set_phone_link_provider(lambda: (self._dashboard.get_url(), self._dashboard.fingerprint()))
                def _on_frame(b64):
                    try:
                        from PyQt6.QtCore import QMetaObject, Qt, Q_ARG
                        self.ui.show_phone_screen_frame(b64)
                    except Exception:
                        pass
                self._dashboard.set_screen_frame_callback(_on_frame)
                try:
                    self._dashboard._loop = asyncio.get_running_loop()
                except Exception:
                    pass
                try:
                    from core.audio_stream_server import open_loopback
                    self._pc_audio_capture = open_loopback(
                        Path(__file__).resolve().parent,
                        self._dashboard.send_pc_audio,
                        logger=lambda msg: self.ui.write_log("SYS: " + msg))
                    self._dashboard._pc_audio_available = self._pc_audio_capture is not None
                    if self._pc_audio_capture is not None:
                        self._dashboard._pc_audio_channels = int(self._pc_audio_capture.channels)
                except Exception as exc:
                    print(f"[Dashboard] Áudio de saída indisponível: {exc}")
                _dash_mod._ACTIVE_DASHBOARD = self._dashboard
                asyncio.create_task(self._dashboard.serve())
                asyncio.create_task(self._process_dashboard_commands())
            except Exception as e:
                print(f"[Dashboard] Disabled: {e}")
                self._dashboard = None

            while not self._shutdown_event.is_set():
                try:
                    await self._ensure_network()                
                    print("[JARVIS] Connecting...")
                    self.ui.set_state("THINKING")
                    _resumed_with = self._resume_handle is not None
                    config = self._build_config()

                    client = genai.Client(
                        api_key=_get_api_key(),
                        http_options={"api_version": "v1alpha" if self._enhanced_live else "v1beta"}
                    )

                    async with (
                        client.aio.live.connect(model=LIVE_MODEL, config=config) as session,
                        asyncio.TaskGroup() as tg,
                    ):
                        self.session          = session
                        self.audio_in_queue   = asyncio.Queue()
                        self.out_queue        = asyncio.Queue(maxsize=200)
                        self._turn_done_event = asyncio.Event()

                        self._pending_vision       = None
                        self._vision_cam_active    = False
                        self._vision_close_pending = False
                        self._vision_busy          = False
                        self._vision_last_time     = 0.0
                        self._interrupted          = False

                        print("[JARVIS] Connected.")
                        self._net_fail = 0
                        self._offline_mode().prepare_async()    
                        if _resumed_with:
                            self.ui.write_log("SYS: Reconnected — conversation restored.")

                        if self.is_background or self._wake_enabled or self._ambient_triggers is not None:
                            if self._wake_enabled:
                                self._ensure_wake_detector()
                            self._awake = False
                            self.ui.set_state("SLEEPING")
                            if self.is_background:
                                msg = "SYS: JARVIS em segundo plano (standby). Aguardando 2 palmas ou “Vamos Acordar” / “Acorda Jarvis”..."
                                print("[JARVIS] " + msg)
                                self.ui.write_log(msg)
                                # hide() DEVE rodar na thread da UI — chamar daqui derruba o Qt
                                try:
                                    from PyQt6.QtCore import QTimer, QMetaObject, Qt
                                    win = self.ui._win
                                    try:
                                        QMetaObject.invokeMethod(win, "hide", Qt.ConnectionType.QueuedConnection)
                                    except Exception:
                                        QTimer.singleShot(0, win.hide)
                                except Exception as hide_exc:
                                    print(f"[JARVIS] Não foi possível ocultar a janela: {hide_exc}")
                            else:
                                msg = "SYS: JARVIS online — diga “Vamos Acordar” / “Olá Jarvis” ou bata 2 palmas para ativar."
                                print("[JARVIS] " + msg)
                                self.ui.write_log(msg)
                        else:
                            self._awake = True
                            self.ui.set_state("LISTENING")
                            self.ui.write_log("SYS: JARVIS online.")

                        if self._dashboard:
                            await self._dashboard.broadcast({"type": "status", "state": "active"})

                        self._reconnect_event.clear()
                        tg.create_task(self._watch_reconnect())
                        tg.create_task(self._watch_link())
                        tg.create_task(self._send_realtime())
                        tg.create_task(self._listen_audio())
                        tg.create_task(self._receive_audio())
                        tg.create_task(self._play_audio())
                        tg.create_task(self._run_system_monitor())
                        tg.create_task(self._run_background_monitor())
                        tg.create_task(self._run_proactive_mode())
                        tg.create_task(self._run_sleep_watch())
                        print("[JARVIS] Sessão ao vivo ativa — mic e gatilhos em execução (não feche esta janela do terminal).")
                        if self._dashboard:
                            tg.create_task(self._relay_phone_audio())

                        if not self._briefing_sent and get_brief_enabled() and self._awake:
                            self._briefing_sent = True
                            tg.create_task(self._send_startup_briefing())

                except asyncio.CancelledError:
                    if self._shutdown_event.is_set():
                        self.ui.write_log("SYS: Shutdown requested; live session tasks are stopping.")
                        break
                    raise
                except KeyboardInterrupt:
                    raise
                except SystemExit:
                    raise
                except BaseException as e:
                    if _is_reconnect_signal(e):
                        print("[JARVIS] Voluntary reconnect requested.")
                        if not _keep_context_of(e):
                            self._resume_handle = None
                        self._conn_backoff = 0
                        continue

                    if _off.is_network_error(e):
                        self._net_fail += 1
                        self._conn_backoff = 2
                        self.set_speaking(False)
                        await asyncio.sleep(1)
                        continue

                    if _resumed_with and (
                        "resum" in str(e).lower()
                        or "handle" in str(e).lower()
                        or "INVALID_ARGUMENT" in str(e)
                        or "NOT_FOUND" in str(e)
                    ):
                        print("[JARVIS] 🔗 Resumption handle rejected — starting a fresh session")
                        self.ui.write_log("SYS: Could not restore the conversation — starting fresh.")
                        self._resume_handle = None
                        self._conn_backoff = 0
                        continue

                    err_str = str(e)
                    print(f"[JARVIS] Error ({type(e).__name__}): {e}")
                    traceback.print_exc()

                    if self._tuned_live and (
                        "INVALID_ARGUMENT" in err_str
                        or "Unknown name" in err_str
                        or "unexpected keyword" in err_str
                        or "realtime_input" in err_str.lower()
                        or "media_resolution" in err_str.lower()
                        or "thinking" in err_str.lower()
                    ):
                        self._tuned_live = False
                        print("[JARVIS] Live tuning rejected — reconnecting without it.")
                        continue

                    if self._enhanced_live and (
                        "INVALID_ARGUMENT" in err_str
                        or "proactiv" in err_str.lower()
                        or "Unknown name" in err_str
                        or "unexpected keyword" in err_str
                    ):
                        self._enhanced_live = False
                        self.ui.write_log(
                            "SYS: Proactive audio unavailable — reconnecting without it."
                        )
                        continue

                    if "API key not valid" in err_str or "1007" in err_str:
                        self.ui.write_log("ERR: API key invalid — please re-enter your key.")
                        self.ui.set_state("SLEEPING")
                        self.ui.prompt_reconfig()
                        while not self.ui._win._ready:
                            await asyncio.sleep(1)
                        print("[JARVIS] New API key saved — reconnecting...")
                        _conn_backoff = 3
                        continue

                    is_net_err = any(k in err_str for k in (
                        "TimeoutError", "timed out", "getaddrinfo", "CancelledError",
                        "ConnectionRefusedError", "OSError", "Cannot connect",
                    ))
                    if is_net_err:
                        _conn_backoff = min(getattr(self, "_conn_backoff", 3) * 2, 60)
                        self._conn_backoff = _conn_backoff
                        self.ui.write_log(
                            f"NET: Connection failed — retrying in {_conn_backoff}s. "
                            "(a VPN may be required)"
                        )
                    else:
                        self._conn_backoff = 3
                finally:
                    self.session = None
                    if len(self._session_log) >= 3:
                        asyncio.create_task(self._save_session_summary())

                self.set_speaking(False)
                self.ui.set_state("SLEEPING")

                if self._dashboard:
                    await self._dashboard.broadcast({"type": "status", "state": "sleeping"})

                delay = getattr(self, "_conn_backoff", 3)
                print(f"[JARVIS] Reconnecting in {delay}s...")
                await asyncio.sleep(delay)

def _install_memory_tuning(app):
    def _settle():
        try:
            import gc
            gc.collect()
            gc.freeze()                                
            gc.set_threshold(20000, 20, 20)
        except Exception:
            pass
    try:
        from PyQt6.QtCore import QTimer
        QTimer.singleShot(15000, _settle)
        if _platform.system() != "Windows":
            return
        import ctypes
        k32, ps = ctypes.windll.kernel32, ctypes.windll.psapi
        k32.GetCurrentProcess.restype = ctypes.c_void_p
        ps.EmptyWorkingSet.argtypes = [ctypes.c_void_p]

        def trim():
            try:
                ps.EmptyWorkingSet(k32.GetCurrentProcess())
            except Exception:
                pass

        def trim_if_idle():
            if app.activeWindow() is None:             
                trim()
        QTimer.singleShot(20000, trim)
        tm = QTimer(app)
        tm.setInterval(60000)
        tm.timeout.connect(trim_if_idle)
        tm.start()
        app._trim_timer = tm
    except Exception:
        pass


def main():
    from core.console import install_terminal_styling
    install_terminal_styling()
    threading.Thread(target=_prewarm_heavy_imports, daemon=True, name="prewarm").start()
    ui = JarvisUI()
    shutdown_requested = threading.Event()
    jarvis_ref = {"instance": None}

    def request_shutdown():
        shutdown_requested.set()
        instance = jarvis_ref.get("instance")
        if instance is not None:
            instance.stop()

    app = getattr(ui.root, "_app", None)
    if app is not None:
        # Evita o processo morrer ao esconder a janela no modo 2º plano
        try:
            app.setQuitOnLastWindowClosed(False)
        except Exception:
            pass
        app.aboutToQuit.connect(request_shutdown)
        _install_memory_tuning(app)

    def runner():
        jarvis = None
        try:
            while not shutdown_requested.is_set() and not ui._win._ready:
                time.sleep(0.25)
            if shutdown_requested.is_set():
                return
            jarvis = JarvisLive(ui)
            jarvis_ref["instance"] = jarvis
            if shutdown_requested.is_set():
                jarvis.stop()
                return
            asyncio.run(jarvis.run())
        except asyncio.CancelledError:
            if not shutdown_requested.is_set():
                raise
        except KeyboardInterrupt:
            print("\n🔴 Shutting down...")
        finally:
            jarvis_ref["instance"] = None
            if jarvis is not None:
                jarvis._run_task = None
                jarvis._loop = None

    runner_thread = threading.Thread(target=runner, daemon=True, name="jarvis-live-runner")
    runner_thread.start()
    try:
        ui.root.mainloop()
    finally:
        request_shutdown()
        runner_thread.join(timeout=8.0)
        if runner_thread.is_alive():
            print("[JARVIS] Runner did not stop within 8 seconds; leaving it as a daemon thread.")

if __name__ == "__main__":
    main()

#by GDEV4Jarvis

