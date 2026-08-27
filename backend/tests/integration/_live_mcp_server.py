"""Shared helper for tests that spin up a REAL MCPServer (uvicorn + the
official SDK) to test against, rather than mocking our own abstraction
boundary.

Includes a readiness probe beyond "uvicorn accepted the socket": these
tests were observed flaking intermittently (`SSE stream ended without a
response` / `ASGI callable returned without completing response`) when run
as part of the full suite rather than in isolation. `uvicorn.Server.started`
only means the server is accepting TCP connections — the ASGI app's own
async lifespan startup (which spins up the SDK's internal streamable-HTTP
session manager) can still be settling for a brief window after that,
especially under the contention of several such servers starting close
together elsewhere in the suite. Probing with a real handshake-and-close
loop, rather than a fixed sleep, waits for exactly the condition that
matters instead of guessing a duration.
"""

from __future__ import annotations

import asyncio
import socket

import uvicorn
from mcp.server.mcpserver import MCPServer

from app.mcp_client.client import McpConnection, McpConnectionError


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class RunningMcpServer:
    def __init__(self, url: str, uv_server: uvicorn.Server, task: asyncio.Task):
        self.url = url
        self._uv_server = uv_server
        self._task = task

    async def stop(self) -> None:
        self._uv_server.should_exit = True
        await self._task


async def start_mcp_test_server(server: MCPServer) -> RunningMcpServer:
    port = free_port()
    app = server.streamable_http_app(host="127.0.0.1")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    uv_server = uvicorn.Server(config)
    task = asyncio.create_task(uv_server.serve())

    for _ in range(100):
        if uv_server.started:
            break
        await asyncio.sleep(0.05)
    else:
        uv_server.should_exit = True
        await task
        raise RuntimeError("test MCP server did not start in time")

    url = f"http://127.0.0.1:{port}/mcp"

    last_error: Exception | None = None
    for _ in range(30):
        try:
            async with McpConnection(url, "streamable_http"):
                pass
            break
        except McpConnectionError as exc:
            last_error = exc
            await asyncio.sleep(0.1)
    else:
        uv_server.should_exit = True
        await task
        raise RuntimeError(f"test MCP server never became ready: {last_error}")

    return RunningMcpServer(url, uv_server, task)
