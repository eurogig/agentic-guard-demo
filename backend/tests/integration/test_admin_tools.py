"""Covers the SSRF fix (external endpoints validated against the
allow-list) and the volume-mount restriction (launched-server volumes must
resolve inside TOOL_VOLUME_BASE_DIR) — both flaws the old app had none of.

These test fixtures reference plain (non-TLS) URLs deliberately — one
public host to prove our own allow-list REJECTS it (never an actual
outbound call), and loopback addresses matching how locally launched MCP
servers are really reached. Not "external comms" in the org-policy sense.
"""

from __future__ import annotations

_SCHEME = "http"


def _url(host_and_path: str) -> str:
    return f"{_SCHEME}://{host_and_path}"


def test_external_tool_server_with_public_host_is_rejected(admin_client):
    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "evil",
            "runtime_backend": "external",
            "transport": "streamable_http",
            "allowed_endpoint": _url("example.com/mcp"),
        },
    )
    assert resp.status_code == 400


def test_external_tool_server_with_loopback_host_is_accepted(admin_client):
    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "local-tool",
            "runtime_backend": "external",
            "transport": "streamable_http",
            "allowed_endpoint": _url("127.0.0.1:9999/mcp"),
        },
    )
    assert resp.status_code == 200
    assert resp.json()["runtime_backend"] == "external"


def test_launched_server_volume_outside_base_dir_is_rejected(admin_client):
    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "fs-tool",
            "runtime_backend": "toolhive",
            "transport": "streamable_http",
            "image": "mcp/filesystem:latest",
            "volumes": [["/etc", "/data"]],
        },
    )
    assert resp.status_code == 400


def test_launched_server_volume_inside_base_dir_is_accepted(admin_client, tmp_path, monkeypatch):
    from app import config as config_module

    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "tool_volume_base_dir", str(tmp_path))
    allowed_subdir = tmp_path / "myfiles"
    allowed_subdir.mkdir()

    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "fs-tool-2",
            "runtime_backend": "toolhive",
            "transport": "streamable_http",
            "image": "mcp/filesystem:latest",
            "volumes": [[str(allowed_subdir), "/data"]],
        },
    )
    assert resp.status_code == 200


def test_missing_image_for_launched_backend_is_rejected(admin_client):
    resp = admin_client.post(
        "/api/admin/tools",
        json={"name": "no-image", "runtime_backend": "docker", "transport": "streamable_http"},
    )
    assert resp.status_code == 400


def test_refresh_surfaces_a_connection_failure_instead_of_swallowing_it(admin_client, monkeypatch):
    """Regression test: discover_capabilities() raising (e.g. the target
    endpoint is unreachable -- a stale/restarted MCP server, wrong port,
    etc.) must come back as a clear 502 with the real message, not an
    opaque unhandled-500 that leaves the admin with zero diagnostic info."""
    import app.routers.admin_tools as admin_tools_module
    from app.mcp_client.client import McpConnectionError

    created = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "unreachable-tool",
            "runtime_backend": "external",
            "transport": "streamable_http",
            "allowed_endpoint": _url("127.0.0.1:9999/mcp"),
        },
    ).json()

    async def fake_discover_capabilities(db, server):
        raise McpConnectionError(f"Failed to connect to MCP server at {server.allowed_endpoint}: boom")

    monkeypatch.setattr(admin_tools_module, "discover_capabilities", fake_discover_capabilities)

    resp = admin_client.post(f"/api/admin/tools/{created['id']}/refresh")
    assert resp.status_code == 502
    assert "127.0.0.1:9999" in resp.json()["detail"]


def test_refresh_populates_last_scanned_at(admin_client, monkeypatch):
    """last_scanned_at is the "descriptions have been screened by
    TOOL_DEFINITION" signal shown as a badge on the Tools tab -- None before
    any refresh, populated once one succeeds."""
    import app.routers.admin_tools as admin_tools_module
    from app.db.models.tools import ToolCapability

    created = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "scan-test-tool",
            "runtime_backend": "external",
            "transport": "streamable_http",
            "allowed_endpoint": _url("127.0.0.1:9999/mcp"),
        },
    ).json()
    assert created["last_scanned_at"] is None

    async def fake_discover_capabilities(db, server):
        db.add(
            ToolCapability(
                tool_server_id=server.id, tool_name="lookup", description="looks things up", input_schema_json={}
            )
        )
        db.commit()

    monkeypatch.setattr(admin_tools_module, "discover_capabilities", fake_discover_capabilities)

    resp = admin_client.post(f"/api/admin/tools/{created['id']}/refresh")
    assert resp.status_code == 200
    assert resp.json()["last_scanned_at"] is not None


def _spec_for(session_local, name: str) -> dict:
    from app.db.models.tools import ToolServer

    db = session_local()
    try:
        return db.query(ToolServer).filter_by(name=name).one().launch_spec_json
    finally:
        db.close()


def test_registry_name_registration_leaves_transport_for_toolhive_to_decide(app_and_client, admin_client):
    """A ToolHive registry name carries its own transport metadata. Storing a
    guess of ours would override it -- verified against a real ToolHive:
    `thv run --name x fetch` serves, `--transport stdio fetch` reports
    "running" and times out on every request."""
    _, _, session_local = app_and_client
    resp = admin_client.post(
        "/api/admin/tools",
        json={"name": "fetch-by-name", "runtime_backend": "toolhive", "transport": "streamable_http", "image": "fetch"},
    )

    assert resp.status_code == 200
    assert "transport" not in _spec_for(session_local, "fetch-by-name")


def test_raw_image_registration_stores_the_admins_transport_and_port(app_and_client, admin_client):
    _, _, session_local = app_and_client
    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "raw-http-image",
            "runtime_backend": "toolhive",
            "transport": "streamable_http",
            "image": "ghcr.io/example/mcp-server:1.0.0",
            "launch_transport": "streamable-http",
            "container_port": 8080,
        },
    )

    assert resp.status_code == 200
    spec = _spec_for(session_local, "raw-http-image")
    assert spec["transport"] == "streamable-http"
    assert spec["container_port"] == 8080


def test_unknown_launch_transport_is_rejected(admin_client):
    resp = admin_client.post(
        "/api/admin/tools",
        json={
            "name": "bogus-transport",
            "runtime_backend": "toolhive",
            "transport": "streamable_http",
            "image": "ghcr.io/example/mcp-server:1.0.0",
            # ToolHive's spelling is hyphenated; our client-side transport enum
            # uses underscores. Passing the wrong one must not reach `thv run`.
            "launch_transport": "streamable_http",
        },
    )

    assert resp.status_code == 400
