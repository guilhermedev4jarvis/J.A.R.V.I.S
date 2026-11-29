from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def test_mcp_config_loads_streamable_http_and_expands_env(tmp_path, monkeypatch):
    from core import mcp_client

    config = tmp_path / "mcp_servers.json"
    config.write_text(json.dumps({"servers": [{
        "name": "local-docs",
        "enabled": True,
        "transport": "streamable_http",
        "url": "http://127.0.0.1:8765/mcp",
        "headers": {"Authorization": "Bearer ${JARVIS_MCP_TEST_TOKEN}"},
    }]}), encoding="utf-8")
    monkeypatch.setattr(mcp_client, "_CONFIG_CANDIDATES", (config,))
    monkeypatch.setenv("JARVIS_MCP_TEST_TOKEN", "test-token")

    servers = mcp_client._load_server_list()
    assert len(servers) == 1
    assert servers[0]["transport"] == "streamable_http"
    assert servers[0]["headers"]["Authorization"] == "Bearer test-token"


def test_mcp_sync_bridge_reuses_one_event_loop():
    from core import mcp_client

    async def loop_id():
        return id(asyncio.get_running_loop())

    first = mcp_client._run_async(loop_id())
    second = mcp_client._run_async(loop_id())
    assert first == second
    mcp_client.shutdown()
