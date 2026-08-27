"""Thin wrapper around the OFFICIAL `mcp` Python SDK — no hand-rolled
JSON-RPC framing or transport-sniffing heuristics like the old app's
`backend/mcp.py`. Transport (SSE vs streamable HTTP) is decided explicitly
by the caller (from `ToolServer.transport`/`RuntimeEndpoint.transport`),
never guessed from response bodies.

Verified against the actually-installed SDK version rather than assumed
from memory — in particular `streamable_http_client`/`sse_client` both
yield a plain `(read_stream, write_stream)` 2-tuple in this version, and
result fields are snake_case (`is_error`, `input_schema`), which differs
from older SDK releases.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass
from typing import Any, Optional

from mcp.client.session import ClientSession
from mcp.client.sse import sse_client
from mcp.client.streamable_http import streamable_http_client


@dataclass
class DiscoveredTool:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCallOutcome:
    text: str
    is_error: bool


class McpConnectionError(RuntimeError):
    pass


class McpConnection:
    """One live connection to an MCP server endpoint. Async context manager
    so callers get plain `await conn.list_tools()` / `await
    conn.call_tool(...)` instead of juggling nested `async with` blocks for
    the transport + session lifetime."""

    def __init__(self, url: str, transport: str):
        if transport not in ("sse", "streamable_http"):
            raise ValueError(f"Unsupported MCP transport: {transport!r}")
        self._url = url
        self._transport = transport
        self._stack: Optional[contextlib.AsyncExitStack] = None
        self._session: Optional[ClientSession] = None

    async def __aenter__(self) -> "McpConnection":
        self._stack = contextlib.AsyncExitStack()
        await self._stack.__aenter__()
        try:
            if self._transport == "sse":
                read_stream, write_stream = await self._stack.enter_async_context(sse_client(self._url))
            else:
                read_stream, write_stream = await self._stack.enter_async_context(streamable_http_client(self._url))
            self._session = await self._stack.enter_async_context(ClientSession(read_stream, write_stream))
            await self._session.initialize()
        except BaseException as exc:
            # BaseException, not Exception: when the underlying transport's
            # internal task group can't connect, it cancels its sibling
            # tasks — which surfaces here as asyncio.CancelledError (a
            # BaseException, not an Exception), not the underlying
            # ConnectError. This is a bounded, fully-owned operation (this
            # method's own connection attempt), so translating even a
            # cancellation-shaped failure into McpConnectionError here is
            # intentional — we always re-raise something, never swallow.
            #
            # Best-effort cleanup: unwinding a partially-entered
            # AsyncExitStack whose transport never connected can itself
            # raise (observed: anyio's cancel-scope task-affinity check
            # trips inside the SDK's own transport teardown in this case).
            # That secondary failure must never shadow the real one below.
            try:
                await self._stack.aclose()
            except BaseException:  # noqa: BLE001 — intentionally swallowed, see above
                pass
            self._stack = None
            raise McpConnectionError(f"Failed to connect to MCP server at {self._url}: {exc}") from exc
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._stack is not None:
            await self._stack.__aexit__(exc_type, exc, tb)
        self._session = None
        self._stack = None

    async def list_tools(self) -> list[DiscoveredTool]:
        if self._session is None:
            raise McpConnectionError("list_tools() called outside an active connection")
        result = await self._session.list_tools()
        return [
            DiscoveredTool(name=t.name, description=t.description or "", input_schema=t.input_schema or {})
            for t in result.tools
        ]

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> ToolCallOutcome:
        if self._session is None:
            raise McpConnectionError("call_tool() called outside an active connection")
        result = await self._session.call_tool(name, arguments)
        text_parts = [block.text for block in result.content if getattr(block, "type", None) == "text"]
        return ToolCallOutcome(text="\n".join(text_parts) if text_parts else "", is_error=bool(result.is_error))
