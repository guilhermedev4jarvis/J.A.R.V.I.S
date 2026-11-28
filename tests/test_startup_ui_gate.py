from __future__ import annotations
import hashlib
import unittest
from unittest.mock import patch
from core import preboot_gate

class FakeUI:
    def __init__(self, choices): self.choices = iter(choices); self.logs=[]
    def request_startup_password(self, **_kwargs): return next(self.choices)
    def write_log(self, message): self.logs.append(message)

class StartupGateTests(unittest.TestCase):
    def setUp(self):
        self.expected = lambda: hashlib.sha256(b"test-key").hexdigest()
        self.patcher = patch.object(preboot_gate, "expected_hash", self.expected)
        self.patcher.start()
        preboot_gate._validated = False
    def tearDown(self):
        self.patcher.stop()
        preboot_gate._validated = False
    def test_ui_text_accepts_and_validates(self):
        ui=FakeUI([{"mode":"text","password":"test-key"}])
        self.assertTrue(preboot_gate.run_preboot_gate_ui(ui))
        self.assertTrue(preboot_gate.is_validated())
    def test_cancel_denies(self):
        self.assertFalse(preboot_gate.run_preboot_gate_ui(FakeUI([{"mode":"cancel"}])))
    def test_wrong_password_uses_three_attempts_then_denies(self):
        ui=FakeUI([{"mode":"text","password":"wrong"}]*3)
        self.assertFalse(preboot_gate.run_preboot_gate_ui(ui))
    def test_voice_is_only_used_after_explicit_selection(self):
        with patch.object(preboot_gate, "_voice_password", return_value="test-key") as voice:
            self.assertTrue(preboot_gate.run_preboot_gate_ui(FakeUI([{"mode":"voice"}])))
            voice.assert_called_once()

if __name__ == "__main__": unittest.main()
