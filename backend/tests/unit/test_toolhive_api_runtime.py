"""Covers ToolHiveApiRuntime's request/response shaping against
httpx.MockTransport. Unlike the other mocked-HTTP tests in this suite,
these shapes come from a REAL `thv serve` instance driven live during
development (see the module docstring for the two real bugs that caught:
the single-item GET's different response shape, and the network-isolation
egress-proxy limitation) — not just the OpenAPI spec."""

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


def _workloads_response(*workloads: dict) -> httpx.Response:
    return httpx.Response(200, json={"workloads": list(workloads)})


@pytest.mark.asyncio
async def test_launch_rewrites_127_0_0_1_when_host_override_configured(monkeypatch):
    """Real bug caught in a live Compose run: ToolHive's returned URL uses
    127.0.0.1 meaning "the docker daemon's host," not "this container" --
    without the rewrite our (also containerized) backend can't connect."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        return _workloads_response({"name": "s", "url": f"{_SCHEME}://127.0.0.1:54321/mcp", "proxy_mode": "sse"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL, endpoint_host_override="host.docker.internal")

    endpoint = await runtime.launch(ServerSpec(name="s", image="img"))
    assert endpoint.url == f"{_SCHEME}://host.docker.internal:54321/mcp"


@pytest.mark.asyncio
async def test_launch_does_not_rewrite_when_override_not_configured(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        return _workloads_response({"name": "s", "url": f"{_SCHEME}://127.0.0.1:54321/mcp", "proxy_mode": "sse"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)  # no override -- CLI-mode-equivalent default

    endpoint = await runtime.launch(ServerSpec(name="s", image="img"))
    assert endpoint.url == f"{_SCHEME}://127.0.0.1:54321/mcp"


@pytest.mark.asyncio
async def test_launch_leaves_non_loopback_hosts_alone(monkeypatch):
    """Only rewrite the specific 127.0.0.1/localhost case -- a URL that's
    already something else (e.g. a real hostname) should pass through."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        return _workloads_response({"name": "s", "url": f"{_SCHEME}://mcp-server.internal:8080/mcp", "proxy_mode": "sse"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL, endpoint_host_override="host.docker.internal")

    endpoint = await runtime.launch(ServerSpec(name="s", image="img"))
    assert endpoint.url == f"{_SCHEME}://mcp-server.internal:8080/mcp"


@pytest.mark.asyncio
async def test_launch_creates_then_polls_the_list_endpoint_for_endpoint(monkeypatch):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, str(request.url)))
        if request.method == "POST":
            body = json.loads(request.content)
            assert body["name"] == "fetch"
            assert body["image"] == "ghcr.io/stackloklabs/gofetch/server"
            assert body["network_isolation"] is True
            return httpx.Response(201, json={"name": "fetch", "port": 51003})
        # The single-item GET endpoint is deliberately never used (it
        # returns stored config, not live status) -- only the list endpoint.
        return _workloads_response(
            {
                "name": "fetch",
                "url": f"{_SCHEME}://127.0.0.1:51003/mcp",
                "proxy_mode": "streamable-http",
                "status": "running",
            }
        )

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    spec = ServerSpec(name="fetch", image="ghcr.io/stackloklabs/gofetch/server")

    endpoint = await runtime.launch(spec)

    assert endpoint.url == f"{_SCHEME}://127.0.0.1:51003/mcp"
    assert endpoint.transport == "streamable_http"
    assert endpoint.handle == "fetch"
    assert calls[0] == ("POST", f"{_BASE_URL}/api/v1beta/workloads")
    assert calls[1] == ("GET", f"{_BASE_URL}/api/v1beta/workloads")


@pytest.mark.asyncio
async def test_launch_filters_the_list_by_name(monkeypatch):
    """A real ToolHive instance has other workloads running alongside the
    one we just created (confirmed live) -- the list must be filtered by
    name, not just take the first entry."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "ours", "port": 1})
        return _workloads_response(
            {"name": "someone-elses", "url": f"{_SCHEME}://x/mcp", "proxy_mode": "sse", "status": "running"},
            {"name": "ours", "url": f"{_SCHEME}://y/mcp", "proxy_mode": "streamable-http", "status": "running"},
        )

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    endpoint = await runtime.launch(ServerSpec(name="ours", image="img"))
    assert endpoint.url == f"{_SCHEME}://y/mcp"
    assert endpoint.transport == "streamable_http"


@pytest.mark.asyncio
async def test_launch_maps_volumes_to_permission_profile_write_list(monkeypatch):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            captured["body"] = json.loads(request.content)
            return httpx.Response(201, json={"name": "fs", "port": 1})
        return _workloads_response({"name": "fs", "url": f"{_SCHEME}://x/mcp", "proxy_mode": "streamable-http"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
    spec = ServerSpec(name="fs", image="mcp/filesystem:latest", volumes=[("/host/dir", "/data")])

    await runtime.launch(spec)

    assert captured["body"]["permission_profile"] == {"write": ["/host/dir:/data"]}


@pytest.mark.asyncio
async def test_launch_treats_409_already_exists_as_already_launched(monkeypatch):
    """Real observed scenario: retrying a launch whose workload name
    already exists in ToolHive (DB/ToolHive state drifted apart) must
    recover by fetching the existing workload's endpoint, not fail."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(409, text="workload with name s already exists")
        return _workloads_response({"name": "s", "url": f"{_SCHEME}://already-there/mcp", "proxy_mode": "sse"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    endpoint = await runtime.launch(ServerSpec(name="s", image="img"))
    assert endpoint.url == f"{_SCHEME}://already-there/mcp"
    assert endpoint.transport == "sse"


@pytest.mark.asyncio
async def test_launch_raises_on_non_201(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad image reference")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    with pytest.raises(ToolHiveApiError, match="bad image reference"):
        await runtime.launch(ServerSpec(name="s", image="::not-an-image"))


@pytest.mark.asyncio
async def test_launch_raises_immediately_on_error_status(monkeypatch):
    """Real observed failure mode: network_isolation=True workloads can
    land in status=error (egress-proxy setup failure) rather than just
    never appearing -- must not wait out the full poll budget for this."""
    calls = {"gets": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        calls["gets"] += 1
        return _workloads_response({"name": "s", "status": "error", "status_context": "egress proxy failed"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    with pytest.raises(ToolHiveApiError, match="egress proxy failed"):
        await runtime.launch(ServerSpec(name="s", image="img"))
    assert calls["gets"] == 1, "must not keep polling once status=error is seen"


@pytest.mark.asyncio
async def test_launch_raises_if_endpoint_never_appears(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(201, json={"name": "s", "port": 1})
        return _workloads_response({"name": "s", "status": "starting"})  # never gets a url

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)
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
        return _workloads_response({"name": "x", "status": "running"})

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    assert await runtime.status("x") == "running"


@pytest.mark.asyncio
async def test_status_unknown_when_not_in_list(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return _workloads_response()  # empty -- "x" isn't running

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    assert await runtime.status("x") == "unknown"


@pytest.mark.asyncio
async def test_status_unknown_when_unreachable(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    _client_with_transport(monkeypatch, handler)
    runtime = ToolHiveApiRuntime(base_url=_BASE_URL)

    assert await runtime.status("x") == "unknown"
