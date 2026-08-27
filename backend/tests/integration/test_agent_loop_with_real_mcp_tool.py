"""End-to-end proof that the rebuilt agent loop can actually call a real MCP
tool — the headline capability of this rebuild. Only the LLM is faked (to
avoid a real API call); everything else is real: an actual MCP server
(uvicorn + the official SDK), registered as an "external" tool_servers row,
discovered via app/mcp_client/registry.py, and executed through
app/agent/loop.py's real iterating multi-tool-call state machine.
"""

from __future__ import annotations

import asyncio
import socket

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer

from app.agent.loop import run_agent
from app.db.models.tools import ToolServer
from app.llm.base import LLMProvider, LLMResponse, ToolCall
from app.mcp_client.registry import call_tool_by_name, discover_capabilities, list_tool_specs


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


async def _start_real_weather_server():
    server = MCPServer(name="weather-test-server")

    @server.tool()
    def get_weather(city: str) -> str:
        """Look up the current weather for a city."""
        return f"It is sunny and 72F in {city}."

    port = _free_port()
    app = server.streamable_http_app(host="127.0.0.1")
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    uv_server = uvicorn.Server(config)
    task = asyncio.create_task(uv_server.serve())
    for _ in range(100):
        if uv_server.started:
            break
        await asyncio.sleep(0.05)
    return f"http://127.0.0.1:{port}/mcp", uv_server, task


class _TwoHopWeatherProvider(LLMProvider):
    """Requests the real `get_weather` tool once, then answers using its result."""

    def __init__(self):
        self.calls = 0

    def supports_tools(self, model):
        return True

    async def chat(self, messages, tools, model, temperature):
        self.calls += 1
        if self.calls == 1:
            assert tools and any(t.name == "get_weather" for t in tools), "real tool must be offered to the model"
            return LLMResponse(
                content=None,
                tool_calls=[ToolCall(id="c1", name="get_weather", arguments={"city": "Austin"})],
                finish_reason="tool_calls",
            )
        tool_msg = [m for m in messages if m.role == "tool"][-1]
        return LLMResponse(content=f"The weather report says: {tool_msg.content}", tool_calls=[], finish_reason="stop")


@pytest.mark.asyncio
async def test_agent_loop_calls_a_real_mcp_tool_end_to_end(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    url, uv_server, task = await _start_real_weather_server()
    try:
        server = ToolServer(
            name="weather",
            transport="streamable_http",
            runtime_backend="external",
            launch_spec_json={},
            allowed_endpoint=url,
            enabled=True,
            live_endpoint=url,
        )
        db.add(server)
        db.commit()

        await discover_capabilities(db, server)
        tools = list_tool_specs(db)
        assert any(t.name == "get_weather" for t in tools)

        provider = _TwoHopWeatherProvider()

        async def tool_executor(call: ToolCall) -> tuple[str, bool]:
            return await call_tool_by_name(db, call)

        result = await run_agent(
            db,
            None,
            "what's the weather in Austin?",
            provider,
            "fake-model",
            None,
            tools=tools,
            tool_executor=tool_executor,
        )

        assert result.stopped_reason == "final_answer"
        assert len(result.tool_traces) == 1
        assert result.tool_traces[0].status == "ok"
        assert "sunny" in result.tool_traces[0].result_text
        assert "sunny" in result.response
    finally:
        uv_server.should_exit = True
        await task
        db.close()
