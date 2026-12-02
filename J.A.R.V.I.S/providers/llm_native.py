"""C++17 J.A.R.V.I.S. response and intent provider; no network or API key."""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from .base import DEFAULT_CAPS


def _function_specs(tools) -> dict[str, dict]:
    specs: dict[str, dict] = {}
    for tool in tools or ():
        if not isinstance(tool, dict):
            continue
        function = tool.get("function")
        function = function if isinstance(function, dict) else tool
        name = function.get("name")
        if name:
            specs[str(name)] = function.get("parameters") or {}
    return specs


def _call_for_intent(intent: dict, available: dict[str, dict], index: int) -> dict | None:
    label = str(intent.get("intent") or "")
    entities = intent.get("entities") if isinstance(intent.get("entities"), dict) else {}
    name = ""
    args = dict(entities)
    if label.startswith("action:"):
        name = label.partition(":")[2]
    elif label.startswith("computer_settings:"):
        name = "computer_settings"
        args["action"] = label.partition(":")[2]
    elif label.startswith("pc_control:open_app:"):
        name = "open_app"
        args["app"] = label.rpartition(":")[2]
    elif label.startswith("switch_mode:"):
        name = "switch_operation_mode"
        args["mode"] = label.partition(":")[2]
    schema = available.get(name)
    if schema is None:
        return None
    properties = schema.get("properties") if isinstance(schema, dict) else {}
    properties = properties if isinstance(properties, dict) else {}
    args = {key: value for key, value in args.items() if key in properties}
    required = schema.get("required", ()) if isinstance(schema, dict) else ()
    if any(key not in args for key in required):
        return None
    return {
        "id": f"native_call_{index}_{name}",
        "name": name,
        "args": args,
    }


class NativeLLM:
    """Small adapter from the pipeline contract to native C++ exports."""

    def __init__(self, _cfg: dict):
        self.caps = dict(DEFAULT_CAPS)
        self.caps.update({
            "tools": True,
            "tool_format": "openai",
            "max_tools": 32,
            "max_tool_chars": 12000,
            "vision": False,
            "audio_out": False,
        })

    async def chat(self, messages: list[dict], tools=None, *, stream=True,
                   temperature=None) -> AsyncIterator[dict]:
        from native_brain.bridge import get_brain

        user = next(
            (str(message.get("content") or "") for message in reversed(messages)
             if message.get("role") == "user"),
            "",
        )
        brain = get_brain()
        if not brain.ready:
            raise RuntimeError("O núcleo C++ não carregou o modelo nativo.")

        available = _function_specs(tools)
        if available:
            multi = await asyncio.to_thread(brain.predict_multi_intent, user)
            calls = [
                call for index, intent in enumerate(multi["intents"])
                if isinstance(intent, dict)
                and float(intent.get("confidence") or 0.0) >= 0.50
                for call in [_call_for_intent(intent, available, index)]
                if call is not None
            ]
            if calls:
                from .base import FunctionCall
                yield {"tool_calls": [
                    FunctionCall(id=call["id"], name=call["name"], args=call["args"])
                    for call in calls
                ]}
                return

        response = await asyncio.to_thread(brain.generate_response, user)
        if not response:
            raise RuntimeError("O motor C++ não conseguiu gerar uma resposta.")
        yield {"text": response}


def _make(cfg: dict) -> NativeLLM:
    return NativeLLM(cfg)


PROVIDER = {
    "id": "native",
    "kind": "llm",
    "label": "J.A.R.V.I.S. Native C++",
    "hint": "Inferência, busca e geração extrativa locais; sem servidor ou chave",
    "requires": (),
    "catalog": (
        {"id": "native", "label": "Núcleo C++ local",
         "note": "offline · sem chave · sem serviço externo", "local": True,
         "values": {}},
    ),
    "needs": (),
    "caps": {
        "tools": True,
        "tool_format": "openai",
        "max_tools": 32,
        "max_tool_chars": 12000,
        "vision": False,
    },
    "factory": _make,
}


def available() -> bool:
    return True
