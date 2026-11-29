from __future__ import annotations

import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

from core.action_contracts import ActionCall, ActionExecution, normalize_parameters


def test_action_call_requires_object_parameters():
    assert ActionCall.from_model("demo", {"count": 3}).parameters == {"count": 3}
    with pytest.raises(TypeError):
        ActionCall.from_model("demo", "bad")


def test_action_parameter_coercion_and_validation():
    schema = {"type": "OBJECT", "properties": {
        "count": {"type": "NUMBER"}, "enabled": {"type": "BOOLEAN"},
        "mode": {"type": "STRING", "enum": ["fast", "safe"]},
    }}
    assert normalize_parameters(schema, {"count": "3.5", "enabled": "false", "mode": "safe"}) == {
        "count": 3.5, "enabled": False, "mode": "safe"
    }
    with pytest.raises(ValueError):
        normalize_parameters(schema, {"mode": "unrestricted"})


def test_execution_result_is_structured():
    result = ActionExecution(action="sample", status="done", payload={"verified": True}, elapsed_ms=4.2)
    assert result.as_dict()["status"] == "done"
    assert result.as_dict()["elapsed_ms"] == 4.2
