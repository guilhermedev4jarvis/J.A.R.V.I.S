"""Typed runtime contracts shared by all registered tool handlers."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True)
class ActionCall:
    name: str
    parameters: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_model(cls, name: str, parameters: Any) -> "ActionCall":
        if not isinstance(name, str) or not name.strip():
            raise ValueError("action name must be a non-empty string")
        if parameters is None:
            parameters = {}
        if not isinstance(parameters, Mapping):
            raise TypeError("action parameters must be an object")
        return cls(name=name.strip(), parameters=dict(parameters))


@dataclass(frozen=True)
class ActionExecution:
    action: str
    status: str
    payload: Any = None
    elapsed_ms: float = 0.0
    error_type: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"action": self.action, "status": self.status, "payload": self.payload,
                "elapsed_ms": round(max(0.0, self.elapsed_ms), 2),
                "error_type": self.error_type or None}


def _type_name(spec: Any) -> str:
    return str(spec.get("type", "" ) if isinstance(spec, dict) else "").upper()

def normalize_parameters(schema: Mapping[str, Any] | None, parameters: Any) -> dict[str, Any]:
    """Validate and normalize supplied fields; missing required keys are left to the action.

    Many J.A.R.V.I.S. actions intentionally ask the user for a missing argument,
    so this boundary validates only values that were actually supplied.
    """
    if not isinstance(parameters, Mapping):
        raise TypeError("parameters precisa ser um objeto")
    props = schema.get("properties", {}) if isinstance(schema, Mapping) else {}
    props = props if isinstance(props, Mapping) else {}
    result = dict(parameters)
    for key, value in list(result.items()):
        spec = props.get(key)
        if not isinstance(spec, Mapping) or value is None:
            continue
        kind = _type_name(spec)
        try:
            if kind in ("STRING", "TEXT"):
                if not isinstance(value, str):
                    if isinstance(value, (dict, list, tuple)):
                        raise TypeError("esperava texto")
                    result[key] = str(value)
            elif kind in ("NUMBER", "INTEGER"):
                if isinstance(value, bool):
                    raise TypeError("booleano não é número válido")
                converted = int(value) if kind == "INTEGER" else float(value)
                if kind == "INTEGER" and isinstance(value, float) and not value.is_integer():
                    raise ValueError("esperava número inteiro")
                result[key] = converted
            elif kind in ("BOOLEAN", "BOOL"):
                if isinstance(value, str) and value.strip().lower() in ("true", "1", "yes", "sim"):
                    result[key] = True
                elif isinstance(value, str) and value.strip().lower() in ("false", "0", "no", "não", "nao"):
                    result[key] = False
                elif not isinstance(value, bool):
                    raise TypeError("esperava true/false")
            elif kind == "ARRAY" and not isinstance(value, list):
                raise TypeError("esperava uma lista")
            elif kind == "OBJECT" and not isinstance(value, dict):
                raise TypeError("esperava um objeto")
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"parâmetro '{key}': {exc}") from exc
        allowed = spec.get("enum")
        if isinstance(allowed, (list, tuple)) and result.get(key) is not None and result[key] not in allowed:
            raise ValueError(f"parâmetro '{key}' deve ser um de: {', '.join(map(str, allowed[:12]))}")
    return result


class ExecutionTimer:
    """Monotonic timer used for consistent action latency telemetry."""
    def __init__(self) -> None:
        self.started = time.perf_counter()

    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self.started) * 1000.0


__all__ = ["ActionCall", "ActionExecution", "ExecutionTimer", "normalize_parameters"]
