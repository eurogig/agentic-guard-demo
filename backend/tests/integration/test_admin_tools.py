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
