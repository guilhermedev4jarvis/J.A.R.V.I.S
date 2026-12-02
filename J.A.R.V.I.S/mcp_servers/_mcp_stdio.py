"""MCP stdio server adapter used by J.A.R.V.I.S. local integrations.

When the official MCP Python SDK 2.x is installed this module exposes the
registered actions through its low-level Server + stdio transport. A tiny
JSON-RPC fallback remains for minimal installations and existing tests; it is
not intended to replace the official SDK in production deployments.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import os
import sys
from typing import Any, Callable

log = logging.getLogger(__name__)


def _serve_official_sdk(
    tools: dict[str, dict],
    handlers: dict[str, Callable[[dict], Any]],
) -> bool:
    """Run with the official SDK 2.x; return False only when it is absent."""
    try:
        from mcp.server import Server
        from mcp.server.stdio import stdio_server
        from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool
    except ImportError:
        return False

    tool_fields = getattr(Tool, "model_fields", {}) or {}
    schema_key = "input_schema" if "input_schema" in tool_fields else "inputSchema"
    sdk_tools = []
    for name, meta in tools.items():
        schema = meta.get("inputSchema") or meta.get("input_schema") or {
            "type": "object", "properties": {}
        }
        sdk_tools.append(Tool(
            name=name,
            description=meta.get("description") or name,
            **{schema_key: schema},
        ))

    async def on_list_tools(_ctx, _params):
        return ListToolsResult(tools=sdk_tools)

    async def on_call_tool(_ctx, params):
        name = str(getattr(params, "name", "") or "")
        args = getattr(params, "arguments", None)
        args = args if isinstance(args, dict) else {}
        handler = handlers.get(name)
        if handler is None:
            text = f"Ferramenta desconhecida: {name}"
            is_error = True
        else:
            try:
                result = handler(args)
                if inspect.isawaitable(result):
                    result = await result
                text = result if isinstance(result, str) else json.dumps(
                    result, ensure_ascii=False, default=str
                )
                is_error = False
            except Exception as exc:
                log.exception("MCP handler %s failed", name)
                text = f"Falha na ferramenta {name}: {type(exc).__name__}: {exc}"
                is_error = True
        fields = getattr(CallToolResult, "model_fields", {}) or {}
        error_key = "is_error" if "is_error" in fields else "isError"
        return CallToolResult(
            content=[TextContent(type="text", text=str(text)[:12000])],
            **{error_key: is_error},
        )

    server = Server(
        "jarvis-local-mcp",
        on_list_tools=on_list_tools,
        on_call_tool=on_call_tool,
    )

    async def run_server() -> None:
        async with stdio_server() as (read_stream, write_stream):
            await server.run(
                read_stream,
                write_stream,
                server.create_initialization_options(),
            )

    asyncio.run(run_server())
    return True


def _serve_legacy_jsonrpc(
    tools: dict[str, dict],
    handlers: dict[str, Callable[[dict], Any]],
) -> None:
    """Compatibility path for installations without the optional MCP SDK."""
    def reply(msg_id: Any, result: Any = None, error: Any = None) -> None:
        payload: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id}
        if error is not None:
            payload["error"] = error
        else:
            payload["result"] = result
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        msg_id = req.get("id")
        method = req.get("method") or ""
        params = req.get("params") or {}
        try:
            if method in ("initialize", "notifications/initialized"):
                if method == "initialize":
                    reply(msg_id, {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "jarvis-local-mcp", "version": "2.0"},
                    })
                continue
            if method == "tools/list":
                listing = []
                for name, meta in tools.items():
                    listing.append({
                        "name": name,
                        "description": meta.get("description") or name,
                        "inputSchema": meta.get("inputSchema") or meta.get("input_schema")
                        or {"type": "object", "properties": {}},
                    })
                reply(msg_id, {"tools": listing})
                continue
            if method == "tools/call":
                name = (params.get("name") if isinstance(params, dict) else None) or ""
                args = (params.get("arguments") if isinstance(params, dict) else {}) or {}
                if name not in handlers:
                    reply(msg_id, error={"code": -32601, "message": f"Unknown tool: {name}"})
                    continue
                result = handlers[name](args if isinstance(args, dict) else {})
                if inspect.isawaitable(result):
                    result = asyncio.run(result)
                text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
                reply(msg_id, {"content": [{"type": "text", "text": str(text)}]})
                continue
            if msg_id is not None:
                reply(msg_id, error={"code": -32601, "message": f"Method not found: {method}"})
        except Exception as exc:
            if msg_id is not None:
                reply(msg_id, error={"code": -32000, "message": str(exc)[:300]})


def serve(tools: dict[str, dict], handlers: dict[str, Callable[[dict], Any]]) -> None:
    """Serve a registered tool map over official MCP stdio where available."""
    try:
        force_legacy = (os.getenv("JARVIS_MCP_LEGACY_JSONRPC") or "").strip().lower() in ("1", "true", "yes")
        if not force_legacy and _serve_official_sdk(tools, handlers):
            return
    except ImportError:
        # A partially installed SDK should not silently downgrade to the
        # compatibility wire protocol: surface its broken installation.
        raise
    _serve_legacy_jsonrpc(tools, handlers)
