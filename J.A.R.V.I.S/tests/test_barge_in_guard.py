from __future__ import annotations

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

from core.echo import EchoGuard


def test_echo_guard_counts_user_voice_without_acoustic_echo():
    guard = EchoGuard()
    pcm = (np.ones(1024, dtype="<i2") * 1500).tobytes()
    for _ in range(guard.required_blocks):
        assert guard.is_user_speech(pcm, 16000, 0.2) is True
    assert guard.interrupt_ready is True
    guard.reset()
    assert guard.interrupt_ready is False
