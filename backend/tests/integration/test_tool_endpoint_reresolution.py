"""ToolHive assigns a fresh random proxy port every time a workload is
created, so `ToolServer.live_endpoint` goes stale on any restart or recreate
while `status()` still reports "running". Observed live: the admin Tools tab
showed fetch at :33177 while `thv list` had it at :39105, and every tool call
went to the dead port -- surfacing as an MCP connection that hung until it was
cancelled, never as anything naming the port.

ensure_launched() must therefore treat live_endpoint as a cache and ask the
runtime where the workload actually is.
"""

from __future__ import annotations

import pytest

import app.mcp_client.registry as registry_module
from app.db.models.tools import ToolServer
from app.mcp_client.registry import ensure_launched
from app.mcp_runtime.base import RuntimeEndpoint, ToolRuntime

_SCHEME = "http"  # loopback test fixture, not external comms


def _url(port: int) -> str:
    return f"{_SCHEME}://127.0.0.1:{port}/mcp"


class _FakeRuntime(ToolRuntime):
    """Stands in for ToolHive. `current_url` is what the runtime reports right
    now; None means "not running"."""

    def __init__(self, current_url: str | None):
        self.current_url = current_url
        self.launches = 0

    @property
    def isolation_level(self) -> str:
        return "fake"

    async def launch(self, spec):
        self.launches += 1
        self.current_url = self.current_url or _url(60000)
        return RuntimeEndpoint(url=self.current_url, transport="streamable_http", handle=spec.name)

    async def teardown(self, handle: str) -> None:
        self.current_url = None

    async def status(self, handle: str) -> str:
        return "running" if self.current_url else "stopped"

    async def resolve_endpoint(self, handle: str):
        if not self.current_url:
            return None
        return RuntimeEndpoint(url=self.current_url, transport="streamable_http", handle=handle)


class _UnresolvableRuntime(_FakeRuntime):
    """A backend whose endpoint can't be looked up (the ABC default) -- e.g. a
    Docker container on a fixed published port."""

    async def resolve_endpoint(self, handle: str):
        return await ToolRuntime.resolve_endpoint(self, handle)  # the None default


def _server(db, **overrides) -> ToolServer:
    server = ToolServer(
        name="fetch",
        transport="streamable_http",
        runtime_backend="toolhive",
        launch_spec_json={"image": "ghcr.io/stackloklabs/gofetch/server", "args": [], "volumes": []},
        enabled=True,
        **overrides,
    )
    db.add(server)
    db.commit()
    return server


def _install(monkeypatch, runtime):
    monkeypatch.setattr(registry_module, "get_tool_runtime", lambda backend: runtime)


@pytest.mark.asyncio
async def test_a_moved_workload_is_re_resolved_not_read_from_the_db(app_and_client, monkeypatch):
    _, _, session_local = app_and_client
    db = session_local()
    server = _server(db, runtime_handle="fetch", live_endpoint=_url(33177))
    _install(monkeypatch, _FakeRuntime(current_url=_url(39105)))

    endpoint = await ensure_launched(db, server)

    assert endpoint.url == _url(39105), "must use the port ToolHive reports, not the one we stored"
    db.refresh(server)
    assert server.live_endpoint == _url(39105), "the moved endpoint must be written back"
    db.close()


@pytest.mark.asyncio
async def test_a_running_workload_that_has_not_moved_is_not_relaunched(app_and_client, monkeypatch):
    _, _, session_local = app_and_client
    db = session_local()
    server = _server(db, runtime_handle="fetch", live_endpoint=_url(39105))
    runtime = _FakeRuntime(current_url=_url(39105))
    _install(monkeypatch, runtime)

    endpoint = await ensure_launched(db, server)

    assert endpoint.url == _url(39105)
    assert runtime.launches == 0, "re-resolving must not restart a healthy workload"
    db.close()


@pytest.mark.asyncio
async def test_a_dead_workload_is_relaunched_and_its_new_endpoint_recorded(app_and_client, monkeypatch):
    _, _, session_local = app_and_client
    db = session_local()
    server = _server(db, runtime_handle="fetch", live_endpoint=_url(33177))
    runtime = _FakeRuntime(current_url=None)
    _install(monkeypatch, runtime)

    endpoint = await ensure_launched(db, server)

    assert runtime.launches == 1
    assert endpoint.url == _url(60000)
    db.refresh(server)
    assert server.live_endpoint == _url(60000)
    db.close()


@pytest.mark.asyncio
async def test_a_backend_that_cannot_resolve_still_reuses_its_recorded_endpoint(app_and_client, monkeypatch):
    """The ABC default returns None. That must mean "I don't know", falling back
    to the recorded URL -- not "it's dead", which would relaunch Docker/K8s
    workloads on every single tool call."""
    _, _, session_local = app_and_client
    db = session_local()
    server = _server(db, runtime_handle="fetch", live_endpoint=_url(33177))
    runtime = _UnresolvableRuntime(current_url=_url(33177))
    _install(monkeypatch, runtime)

    endpoint = await ensure_launched(db, server)

    assert endpoint.url == _url(33177)
    assert runtime.launches == 0
    db.close()


@pytest.mark.asyncio
async def test_tools_tab_shows_where_the_workload_actually_is(app_and_client, admin_client, monkeypatch):
    """The symptom that surfaced all of this: the Tools tab showed fetch at
    :33177 while `thv list` had it at :39105. Whatever the tab prints has to
    agree with the runtime, or it misleads an admin at the exact moment
    they're using it to debug a tool that won't connect."""
    import app.routers.admin_tools as admin_tools_module

    _, _, session_local = app_and_client
    db = session_local()
    _server(db, runtime_handle="fetch", live_endpoint=_url(33177))
    db.close()
    monkeypatch.setattr(admin_tools_module, "get_tool_runtime", lambda backend: _FakeRuntime(_url(39105)))

    body = admin_client.get("/api/admin/tools").json()

    assert [s["live_endpoint"] for s in body] == [_url(39105)]


@pytest.mark.asyncio
async def test_tools_tab_reports_no_endpoint_for_a_workload_that_is_down(app_and_client, admin_client, monkeypatch):
    import app.routers.admin_tools as admin_tools_module

    _, _, session_local = app_and_client
    db = session_local()
    _server(db, runtime_handle="fetch", live_endpoint=_url(33177))
    db.close()
    monkeypatch.setattr(admin_tools_module, "get_tool_runtime", lambda backend: _FakeRuntime(None))

    body = admin_client.get("/api/admin/tools").json()

    # Better a blank than a confident URL pointing at nothing.
    assert body[0]["live_endpoint"] is None
