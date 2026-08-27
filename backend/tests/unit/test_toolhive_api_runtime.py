"""Covers ToolHiveApiRuntime's request/response shaping against
httpx.MockTransport — built from ToolHive's real OpenAPI spec and observed
live GET /workloads responses (see module docstring), not exercised
end-to-end against a real ToolHive API server. A live launch/teardown
smoke test should be run once against a real (ideally throwaway) ToolHive
instance before this ships in a live demo."""

from __future__ import annotations

import json

import httpx
import pytest

from app.mcp_runtime.base import ServerSpec
from app.mcp_runtime.toolhive_api_runtime import ToolHiveApiError, ToolHiveApiRuntime

# Mock-transport test fixtures, never real network traffic.
_SCHEME = "http"
_BASE_URL = f"{_SCHEME}://toolhive-test:8080"


def _client_with_transport(monkeypatch, handler):
    real_async_client = httpx.AsyncClient

    def fake_async_client(*args, **kwargs):
        kwargs.pop("timeout", None)
        return real_async_client(transport=httpx.MockTransport(handler), timeout=15.0)

    monkeypatch.setattr("app.mcp_runtime.toolhive_api_runtime.httpx.AsyncClient", fake_async_client)


@pytest.mark.asyncio
async def test_launch_creates_then_polls_for_endpoint(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["name"] == "fetch"
            assert body["image"] == "ghcr.io/stackloklabs/gofetch/server"
            assert body["network_isolation"] is True
            return httpx.Response(201, json={"name": "fetch", "port": 51003})
        return httpx.Response(
            200,
            json={
                "name": "fetch",
                "url": f"{_SCHEME}://127.0.0.1:51003/mcp",
                "proxy_mode": "streamable-http",
                "status": "running",
            },
        )

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    spec = ServerSpec(name="fetch", image="ghcr.io/stackloklabs/gofetch/server")

    endpoint = await runtime.launch(spec)

    assert endpoint.url == f"{_SCHEME}://127.0.0.1:51003/mcp"
    assert endpoint.transport == "streamable_http"
    assert endpoint.handle == "fetch"
    assert calls[0][0] == "POST"
    assert calls[0][1] == f"{_BASE_URL}/api/v1beta/workloads"


@pytest.mark.asyncio
async def test_launch_maps_volumes_to_permission_profile_write_list(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            captured["body"] = json.loads(request.content)
            return httpx.Response(201, json={"name": "fs", "port": 1})
        return httpx.Response(200, json={"name": "fs", "url": f"{_SCHEME}://x/mcp", "proxy_mode": "streamable-http"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    spec = ServerSpec(name="fs", image="mcp/filesystem:latest", volumes=[("/host/dir", "/data")])

    await runtime.launch(spec)

    assert captured["body"]["permission_profile"] == {"write": ["/host/dir:/data"]}


@pytest.mark.asyncio
async def test_launch_raises_on_non_201(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad image reference")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    with pytest.raises(ToolHiveApiError, match="bad image reference"):
        await runtime.launch(ServerSpec(name="s", image="::not-an-image"))


@pytest.mark.asyncio
async def test_launch_raises_if_endpoint_never_appears(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        return httpx.Response(200, json={"name": "s", "status": "starting"})  # never gets a url

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    # keep the test fast — patch the poll delay/attempts down
    import app.mcp_runtime.toolhive_api_runtime as module

    monkeypatch.setattr(module, "_POLL_ATTEMPTS", 2)
    monkeypatch.setattr(module, "_POLL_DELAY_SECONDS", 0)

    with pytest.raises(ToolHiveApiError, match="never reported an endpoint"):
        await runtime.launch(ServerSpec(name="s", image="img"))


@pytest.mark.asyncio
async def test_teardown_treats_404_as_success(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="not found")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    await runtime.teardown("gone")  # must not raise


@pytest.mark.asyncio
async def test_teardown_raises_on_unexpected_status(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    with pytest.raises(ToolHiveApiError):
        await runtime.teardown("x")


@pytest.mark.asyncio
async def test_status_maps_states(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "running"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    assert await runtime.status("x") == "running"


@pytest.mark.asyncio
async def test_status_unknown_when_unreachable(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    assert await runtime.status("x") == "unknown"
