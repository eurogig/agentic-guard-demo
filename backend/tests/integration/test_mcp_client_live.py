"""Verifies app/mcp_client/client.py against a REAL MCP server speaking the
actual wire protocol (a real uvicorn-served MCPServer instance), not just
against mocks of our own abstraction boundary — mocks would only prove our
code calls our mocks correctly, not that this actually works. This is the
concrete replacement for the old app's hand-rolled JSON-RPC/SSE transport
(backend/mcp.py), which had no equivalent live test at all.
"""

from __future__ import annotations

import asyncio
import socket

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer

from app.mcp_client.client import McpConnection, McpConnectionError


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _build_test_server() -> MCPServer:
    server = MCPServer(name="pytest-mcp-server")

    @server.tool()
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    @server.tool()
    def boom() -> str:
        """Always raises, to exercise the error path."""
        raise ValueError("intentional test failure")

    return server


class _RunningTestServer:
    def __init__(self, url: str, uv_server: uvicorn.Server, task: asyncio.Task):
        self.url = url
        self._uv_server = uv_server
        self._task = task

    async def stop(self):
        self._uv_server.should_exit = True
        await self._task


async def _start_test_server() -> _RunningTestServer:
    server = _build_test_server()
    port = _free_port()
    app = server.streamable_http_app(host="127.0.0.1")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    uv_server = uvicorn.Server(config)
    task = asyncio.create_task(uv_server.serve())
    for _ in range(100):
        if uv_server.started:
            break
        await asyncio.sleep(0.05)
    else:
        raise RuntimeError("test MCP server did not start in time")
    return _RunningTestServer(f"http://127.0.0.1:{port}/mcp", uv_server, task)


@pytest.mark.asyncio
async def test_list_tools_and_call_tool_against_a_real_server():
    running = await _start_test_server()
    try:
        async with McpConnection(running.url, "streamable_http") as conn:
            tools = await conn.list_tools()
            names = {t.name for t in tools}
            assert names == {"add", "boom"}

            outcome = await conn.call_tool("add", {"a": 2, "b": 3})
            assert outcome.is_error is False
            assert "5" in outcome.text
    finally:
        await running.stop()


@pytest.mark.asyncio
async def test_tool_error_is_reported_not_raised():
    running = await _start_test_server()
    try:
        async with McpConnection(running.url, "streamable_http") as conn:
            outcome = await conn.call_tool("boom", {})
            assert outcome.is_error is True
    finally:
        await running.stop()


@pytest.mark.asyncio
async def test_connecting_to_a_dead_endpoint_raises_mcp_connection_error():
    dead_port = _free_port()  # nothing listening here
    with pytest.raises(McpConnectionError):
        async with McpConnection(f"http://127.0.0.1:{dead_port}/mcp", "streamable_http"):
            pass
