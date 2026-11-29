"""
MCP (Model Context Protocol) client for JARVIS.

Connects to external MCP servers (GitHub, filesystem, Notion, Slack, SQL, …)
and exposes their tools in the same shape PluginRecord / tool declarations
already use. Optional dependency: the official `mcp` package.

Nothing here is imported at app startup unless discover_plugins asks for it
and config/mcp_servers.json (or api_keys.json → mcp_servers) lists servers.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import traceback
import threading
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent.parent


_BASE = _base_dir()
_CONFIG_CANDIDATES = (
    _BASE / "config" / "mcp_servers.json",
    _BASE / "config" / "api_keys.json",
)


@dataclass
class MCPTool:
    server: str
    name: str
    description: str
    parameters: dict
    full_name: str  # mcp_<server>__<name> — unique in the global tool namespace


@dataclass
class MCPServerState:
    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    transport: str = "stdio"
    url: str = ""
    env: dict[str, str] = field(default_factory=dict)
    tools: list[MCPTool] = field(default_factory=list)
    error: str = ""
    # session handle kept alive for the process lifetime (best-effort)
    _session: Any = None
    _cm: Any = None
    _http_client: Any = None


_servers: dict[str, MCPServerState] = {}
_logger: Callable[[str], None] = print
_LOOP: asyncio.AbstractEventLoop | None = None
_LOOP_THREAD: threading.Thread | None = None
_LOOP_READY = threading.Event()
_LOOP_LOCK = threading.Lock()


def _ensure_loop() -> asyncio.AbstractEventLoop:
    """Return one long-lived loop so MCP sessions are used on their owner loop."""
    global _LOOP, _LOOP_THREAD
    with _LOOP_LOCK:
        if _LOOP is not None and _LOOP.is_running():
            return _LOOP
        _LOOP_READY.clear()

        def runner() -> None:
            global _LOOP
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            _LOOP = loop
            _LOOP_READY.set()
            loop.run_forever()
            pending = asyncio.all_tasks(loop)
            for task in pending:
                task.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.close()

        _LOOP_THREAD = threading.Thread(target=runner, name="jarvis-mcp-loop", daemon=True)
        _LOOP_THREAD.start()
    if not _LOOP_READY.wait(5.0) or _LOOP is None:
        raise RuntimeError("MCP event loop did not start")
    return _LOOP


def set_logger(fn: Callable[[str], None]) -> None:
    global _logger
    _logger = fn or print


def available() -> bool:
    try:
        import importlib.util
        return importlib.util.find_spec("mcp") is not None
    except Exception:
        return False


def _load_server_list() -> list[dict]:
    """Read MCP server definitions from config.

    Preferred file: config/mcp_servers.json
        { "servers": [ { "name", "command", "args", "env" }, ... ] }

    Fallback: config/api_keys.json key "mcp_servers" (same shape).
    """
    for path in _CONFIG_CANDIDATES:
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if path.name == "mcp_servers.json":
            servers = data.get("servers") if isinstance(data, dict) else data
        else:
            servers = data.get("mcp_servers") if isinstance(data, dict) else None
        # Support list OR dict keyed by server name
        if isinstance(servers, dict):
            normalized = []
            for name, cfg in servers.items():
                if not isinstance(cfg, dict):
                    continue
                item = dict(cfg)
                item.setdefault("name", name)
                normalized.append(item)
            servers = normalized
        if isinstance(servers, list):
            out = []
            for s in servers:
                if not isinstance(s, dict):
                    continue
                if not s.get("name") or s.get("enabled") is False:
                    continue
                transport = str(s.get("transport") or ("streamable_http" if s.get("url") or s.get("endpoint") else "stdio")).lower()
                if transport in ("http", "streamable-http", "streamablehttp"):
                    transport = "streamable_http"
                if transport not in ("stdio", "streamable_http", "sse"):
                    continue
                if transport == "stdio" and not s.get("command"):
                    continue
                if transport != "stdio" and not (s.get("url") or s.get("endpoint")):
                    continue
                item = dict(s)
                item["transport"] = transport
                item["url"] = str(s.get("url") or s.get("endpoint") or "").strip()
                item["env"] = {str(k): _expand_env(str(v)) for k, v in (s.get("env") or {}).items()}
                item["headers"] = {str(k): _expand_env(str(v)) for k, v in (s.get("headers") or {}).items()}
                out.append(item)
            return out
    return []


def _expand_env(value: str) -> str:
    """Expand ${VAR} or ${VAR:-default} using os.environ."""
    import re
    def repl(m):
        body = m.group(1)
        if ":-" in body:
            var, default = body.split(":-", 1)
            return os.environ.get(var, default)
        return os.environ.get(body, "")
    return re.sub(r"\$\{([^}]+)\}", repl, value)


def _sanitize(name: str) -> str:
    out = []
    for ch in (name or "").strip().lower():
        if ch.isalnum() or ch in ("_", "-"):
            out.append(ch if ch != "-" else "_")
    return "".join(out)[:48] or "server"


def _json_schema_to_gemini(schema: dict | None) -> dict:
    """MCP tools use JSON Schema; JARVIS tool decls use Gemini OBJECT style."""
    if not isinstance(schema, dict):
        return {"type": "OBJECT", "properties": {}}
    props_in = schema.get("properties") or {}
    props_out: dict[str, Any] = {}
    type_map = {
        "string": "STRING", "number": "NUMBER", "integer": "NUMBER",
        "boolean": "BOOLEAN", "array": "ARRAY", "object": "OBJECT",
    }
    for key, spec in props_in.items():
        if not isinstance(spec, dict):
            props_out[key] = {"type": "STRING"}
            continue
        t = type_map.get(str(spec.get("type", "string")).lower(), "STRING")
        entry: dict[str, Any] = {"type": t}
        if spec.get("description"):
            entry["description"] = str(spec["description"])[:500]
        if t == "ARRAY" and isinstance(spec.get("items"), dict):
            item_t = type_map.get(str(spec["items"].get("type", "string")).lower(), "STRING")
            entry["items"] = {"type": item_t}
        props_out[key] = entry
    required = schema.get("required")
    out: dict[str, Any] = {"type": "OBJECT", "properties": props_out}
    if isinstance(required, list) and required:
        out["required"] = [str(r) for r in required]
    return out


async def _connect_one(cfg: dict) -> MCPServerState:
    name = _sanitize(str(cfg.get("name") or "server"))
    transport = str(cfg.get("transport") or "stdio").lower()
    command = str(cfg.get("command") or "").strip()
    args = [str(v) for v in (cfg.get("args") or [])]
    env = {str(k): str(v) for k, v in (cfg.get("env") or {}).items()}
    url = str(cfg.get("url") or "").strip()
    state = MCPServerState(name=name, command=command, args=args, env=env, transport=transport, url=url)

    try:
        from mcp import ClientSession
        if transport == "stdio":
            from mcp import StdioServerParameters
            from mcp.client.stdio import stdio_client
        elif transport == "streamable_http":
            from mcp.client.streamable_http import streamable_http_client
        elif transport == "sse":
            from mcp.client.sse import sse_client
        else:
            state.error = f"unsupported transport: {transport}"
            return state
    except Exception as exc:
        state.error = f"MCP SDK indisponível ou incompatível: {type(exc).__name__}: {exc}"
        return state

    stack = AsyncExitStack()
    try:
        if transport == "stdio":
            if not command:
                raise ValueError("transport stdio requires 'command'")
            # Let the SDK provide its platform allow-list (PATH/HOME/etc.) and
            # pass only server-specific variables from the explicit config.
            # Copying the full parent environment can leak unrelated API keys.
            params = StdioServerParameters(command=command, args=args, env=env or None)
            read, write = await stack.enter_async_context(stdio_client(params))
        else:
            if not url.startswith(("http://", "https://")):
                raise ValueError("MCP endpoint must be an http(s) URL")
            headers = {str(k): str(v) for k, v in (cfg.get("headers") or {}).items()}
            client = None
            if headers and transport == "streamable_http":
                # MCP SDK 2.x uses httpx2.AsyncClient for Streamable HTTP.
                # Do not silently substitute httpx.AsyncClient: the transport
                # types are not interchangeable even though their APIs look alike.
                import httpx2
                client = httpx2.AsyncClient(
                    headers=headers,
                    timeout=httpx2.Timeout(30.0, read=300.0),
                )
                await stack.enter_async_context(client)
            if transport == "streamable_http":
                kwargs = {"http_client": client} if client is not None else {}
                streams = await stack.enter_async_context(streamable_http_client(url, **kwargs))
            else:
                kwargs = {"headers": headers} if headers else {}
                streams = await stack.enter_async_context(sse_client(url, **kwargs))
            if not isinstance(streams, (tuple, list)) or len(streams) < 2:
                raise RuntimeError("MCP transport did not provide read/write streams")
            read, write = streams[0], streams[1]

        session = ClientSession(read, write)
        await stack.enter_async_context(session)
        await session.initialize()
        listed = await session.list_tools()
        tools = []
        for tool in getattr(listed, "tools", []) or []:
            raw_name = getattr(tool, "name", "") or ""
            if not raw_name:
                continue
            full = f"mcp_{name}__{_sanitize(raw_name)}"
            tools.append(MCPTool(
                server=name, name=raw_name,
                description=(getattr(tool, "description", None) or f"MCP tool {raw_name} on {name}")[:800],
                parameters=_json_schema_to_gemini(getattr(tool, "inputSchema", None)),
                full_name=full,
            ))
        state.tools = tools
        state._session = session
        state._cm = stack
        state._http_client = client if transport != "stdio" else None
        _logger(f"[MCP] connected {name} ({transport}): {len(tools)} tool(s)")
    except Exception as exc:
        state.error = f"{type(exc).__name__}: {exc}"
        try:
            await stack.aclose()
        except Exception:
            pass
        _logger(f"[MCP] failed {name}: {state.error}")
    return state


def _run_async(coro, timeout: float = 60.0):
    """Run all session operations on the persistent MCP loop."""
    loop = _ensure_loop()
    if threading.current_thread() is _LOOP_THREAD:
        raise RuntimeError("MCP synchronous bridge cannot block its own event-loop thread")
    future = asyncio.run_coroutine_threadsafe(coro, loop)
    try:
        return future.result(timeout=max(1.0, float(timeout)))
    except Exception:
        future.cancel()
        raise

def connect_all(logger: Callable[[str], None] | None = None) -> dict[str, MCPServerState]:
    """Connect every server listed in config. Idempotent for already-live servers."""
    if logger:
        set_logger(logger)
    if not available():
        _logger("[MCP] package 'mcp' not installed — skip (pip install mcp)")
        return {}

    configs = _load_server_list()
    if not configs:
        return {}

    async def _all():
        out: dict[str, MCPServerState] = {}
        for cfg in configs:
            name = _sanitize(str(cfg.get("name") or "server"))
            if name in _servers and _servers[name]._session is not None and not _servers[name].error:
                out[name] = _servers[name]
                continue
            state = await _connect_one(cfg)
            _servers[name] = state
            out[name] = state
        return out

    try:
        return _run_async(_all())
    except Exception as e:
        _logger(f"[MCP] connect_all error: {e}")
        return dict(_servers)


def list_tool_records(
    core_tool_names: set[str] | None = None,
    logger: Callable[[str], None] | None = None,
) -> list[dict]:
    """Return dicts ready to become PluginRecord entries.

    Each dict: name, description, parameters, run, file, valid, behavior, …
    """
    core_tool_names = core_tool_names or set()
    states = connect_all(logger=logger)
    records = []

    for state in states.values():
        if state.error or not state.tools:
            continue
        for tool in state.tools:
            if tool.full_name in core_tool_names:
                continue

            def _make_run(server_name: str, tool_name: str):
                def run(parameters: dict, player=None, session_memory=None, **_kw) -> str:
                    return call_tool(server_name, tool_name, parameters or {})
                return run

            records.append({
                "name": tool.full_name,
                "description": f"[MCP:{tool.server}] {tool.description}",
                "parameters": tool.parameters,
                "run": _make_run(tool.server, tool.name),
                "file": f"mcp:{tool.server}",
                "valid": True,
                "error": "",
                "behavior": "BLOCKING",
                "scheduling": "WHEN_IDLE",
                "tier": "extra",
                "brief": f"MCP {tool.server}/{tool.name}",
            })
    return records


def call_tool(server: str, tool_name: str, arguments: dict | None = None) -> str:
    """Invoke one MCP tool and return a short string result for the model."""
    state = _servers.get(_sanitize(server))
    if not state or state._session is None:
        # Lazy reconnect once
        connect_all()
        state = _servers.get(_sanitize(server))
    if not state or state._session is None:
        return f"MCP server '{server}' is not connected ({getattr(state, 'error', 'missing')})."

    args = arguments if isinstance(arguments, dict) else {}

    async def _call():
        result = await state._session.call_tool(tool_name, arguments=args)
        parts = []
        for block in getattr(result, "content", []) or []:
            text = getattr(block, "text", None)
            if text:
                parts.append(str(text))
            else:
                parts.append(str(block))
        if getattr(result, "isError", False):
            return "MCP error: " + ("\n".join(parts) or "unknown")
        return "\n".join(parts) if parts else "(MCP tool returned no content)"

    try:
        out = _run_async(_call())
        return (out or "")[:8000]
    except Exception as e:
        return f"MCP call failed ({server}/{tool_name}): {type(e).__name__}: {e}"


def shutdown() -> None:
    """Close MCP sessions on the persistent loop they were created on."""
    global _LOOP, _LOOP_THREAD

    async def _close():
        for state in list(_servers.values()):
            try:
                if state._cm is not None:
                    await state._cm.aclose()
            except Exception as exc:
                _logger(f"[MCP] close {state.name}: {type(exc).__name__}: {exc}")
            state._session = None
            state._cm = None
            state._http_client = None

    try:
        if _LOOP is not None and _LOOP.is_running():
            _run_async(_close(), timeout=20.0)
    except Exception as exc:
        _logger(f"[MCP] shutdown warning: {exc}")
    _servers.clear()
    loop = _LOOP
    thread = _LOOP_THREAD
    if loop is not None and loop.is_running():
        loop.call_soon_threadsafe(loop.stop)
    if thread is not None and thread.is_alive() and threading.current_thread() is not thread:
        thread.join(timeout=2.0)
    _LOOP = None
    _LOOP_THREAD = None

def apply_offline_policy(offline: bool) -> dict:
    """Pause internet MCP servers when offline; keep local filesystem/memory."""
    cfg = _load_server_list()
    paused = []
    kept = []
    for s in cfg:
        name = str(s.get("name") or "")
        needs_net = bool(s.get("requires_internet"))
        if offline and needs_net:
            # mark disabled in runtime state
            st = _servers.get(name)
            if st:
                st.error = "paused_offline"
            paused.append(name)
        else:
            kept.append(name)
    return {"offline": offline, "paused": paused, "kept": kept}


def boot_mcp_async(timeout: float = 8.0) -> None:
    """Connect configured MCP servers off the GUI/voice startup thread."""
    import threading as _threading
    if not available():
        _logger("[MCP] pacote Python 'mcp' ausente — instale com pip install mcp")
        return
    configs = _load_server_list()
    if not configs:
        _logger("[MCP] nenhum servidor habilitado na configuração")
        return

    def _run() -> None:
        try:
            states = connect_all()
            connected = sum(1 for st in states.values() if st._session is not None and not st.error)
            _logger(f"[MCP] inicialização concluída: {connected}/{len(configs)} servidor(es) conectado(s)")
        except Exception as exc:
            _logger(f"[MCP] boot fail: {type(exc).__name__}: {exc}")

    _threading.Thread(target=_run, daemon=True, name="mcp-boot").start()

def status_summary() -> dict:
    cfg = _load_server_list()
    out = []
    for s in cfg:
        name = s.get("name")
        st = _servers.get(_sanitize(str(name or ""))) if isinstance(_servers, dict) else None
        out.append({
            "name": name,
            "enabled": s.get("enabled", True),
            "requires_internet": s.get("requires_internet", False),
            "transport": s.get("transport", "stdio"),
            "tools": len(getattr(st, "tools", []) or []) if st else 0,
            "error": getattr(st, "error", "") if st else "",
        })
    return {"servers": out, "mcp_sdk": available()}
