"""Verifies app/mcp_client/client.py against a REAL MCP server speaking the
actual wire protocol (a real uvicorn-served MCPServer instance), not just
against mocks of our own abstraction boundary — mocks would only prove our
code calls our mocks correctly, not that this actually works. This is the
concrete replacement for the old app's hand-rolled JSON-RPC/SSE transport
(backend/mcp.py), which had no equivalent live test at all.
"""

from __future__ import annotations

import pytest
from mcp.server.mcpserver import MCPServer

from app.mcp_client.client import McpConnection, McpConnectionError
from tests.integration._live_mcp_server import free_port, start_mcp_test_server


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


@pytest.mark.asyncio
async def test_list_tools_and_call_tool_against_a_real_server():
    running = await start_mcp_test_server(_build_test_server())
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
    running = await start_mcp_test_server(_build_test_server())
    try:
        async with McpConnection(running.url, "streamable_http") as conn:
            outcome = await conn.call_tool("boom", {})
            assert outcome.is_error is True
    finally:
        await running.stop()


@pytest.mark.asyncio
async def test_connecting_to_a_dead_endpoint_raises_mcp_connection_error():
    dead_port = free_port()  # nothing listening here
    with pytest.raises(McpConnectionError):
        async with McpConnection(f"http://127.0.0.1:{dead_port}/mcp", "streamable_http"):
            pass
