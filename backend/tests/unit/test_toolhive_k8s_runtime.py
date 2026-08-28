"""Covers ToolHiveKubernetesRuntime against a fake CustomObjectsApi (the
constructor accepts an injected `api`, so these tests don't need the real
`kubernetes` package installed or a live cluster). Built from the ToolHive
Operator's documented MCPServer CRD shape and status.url field — see the
module docstring for what's confirmed vs. inferred and still wants live
verification."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from app.mcp_runtime.base import ServerSpec
from app.mcp_runtime.toolhive_k8s_runtime import ToolHiveKubernetesError, ToolHiveKubernetesRuntime

# In-cluster Service DNS URLs used as mock-return fixtures, not real network
# traffic — see url_allowlist.py for the general rationale on these tests.
_SCHEME = "http"


def _svc_url(host_port_path: str) -> str:
    return f"{_SCHEME}://{host_port_path}"


def _fake_api(get_sequence):
    """`get_sequence` is a list of status dicts returned by successive
    get_namespaced_custom_object calls, simulating the resource becoming
    ready over a few polls."""
    api = MagicMock()
    api.create_namespaced_custom_object = MagicMock(return_value={})
    calls = iter(get_sequence)
    api.get_namespaced_custom_object = MagicMock(side_effect=lambda *a, **k: {"status": next(calls)})
    return api


@pytest.mark.asyncio
async def test_launch_creates_resource_with_expected_body():
    api = _fake_api([{"url": _svc_url("mcp-fetch-proxy.toolhive-system.svc.cluster.local:8080/mcp")}])
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    endpoint = await runtime.launch(ServerSpec(name="fetch", image="ghcr.io/stackloklabs/gofetch/server"))

    assert endpoint.url == _svc_url("mcp-fetch-proxy.toolhive-system.svc.cluster.local:8080/mcp")
    assert endpoint.transport == "streamable_http"
    assert endpoint.handle == "fetch"

    _, kwargs = api.create_namespaced_custom_object.call_args
    args = api.create_namespaced_custom_object.call_args.args
    assert args[0] == "toolhive.stacklok.dev"
    assert args[1] == "v1alpha1"
    assert args[2] == "toolhive-system"
    assert args[3] == "mcpservers"
    body = args[4]
    assert body["kind"] == "MCPServer"
    assert body["metadata"] == {"name": "fetch", "namespace": "toolhive-system"}
    assert body["spec"]["image"] == "ghcr.io/stackloklabs/gofetch/server"


@pytest.mark.asyncio
async def test_launch_polls_until_status_url_appears():
    api = _fake_api(
        [
            {"phase": "Pending"},
            {"phase": "Creating"},
            {"url": _svc_url("mcp-fs-proxy.toolhive-system.svc.cluster.local:8080/mcp")},
        ]
    )
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)
    import app.mcp_runtime.toolhive_k8s_runtime as module

    original_delay = module._POLL_DELAY_SECONDS
    module._POLL_DELAY_SECONDS = 0
    try:
        endpoint = await runtime.launch(ServerSpec(name="fs", image="mcp/filesystem:latest"))
    finally:
        module._POLL_DELAY_SECONDS = original_delay

    assert endpoint.url == _svc_url("mcp-fs-proxy.toolhive-system.svc.cluster.local:8080/mcp")
    assert api.get_namespaced_custom_object.call_count == 3


@pytest.mark.asyncio
async def test_launch_raises_if_url_never_appears():
    import app.mcp_runtime.toolhive_k8s_runtime as module

    api = _fake_api([{"phase": "Pending"}] * 5)
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    original_attempts, original_delay = module._POLL_ATTEMPTS, module._POLL_DELAY_SECONDS
    module._POLL_ATTEMPTS, module._POLL_DELAY_SECONDS = 3, 0
    try:
        with pytest.raises(ToolHiveKubernetesError, match="never reported a status.url"):
            await runtime.launch(ServerSpec(name="s", image="img"))
    finally:
        module._POLL_ATTEMPTS, module._POLL_DELAY_SECONDS = original_attempts, original_delay


@pytest.mark.asyncio
async def test_teardown_calls_delete_and_ignores_not_found():
    api = MagicMock()
    api.delete_namespaced_custom_object = MagicMock(side_effect=Exception("404 Not Found"))
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    await runtime.teardown("gone")  # must not raise


@pytest.mark.asyncio
async def test_teardown_raises_on_real_error():
    api = MagicMock()
    api.delete_namespaced_custom_object = MagicMock(side_effect=Exception("500 internal error"))
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    with pytest.raises(ToolHiveKubernetesError):
        await runtime.teardown("x")


@pytest.mark.asyncio
async def test_status_maps_ready_states():
    api = MagicMock()
    api.get_namespaced_custom_object = MagicMock(return_value={"status": {"phase": "Ready"}})
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    assert await runtime.status("x") == "running"


@pytest.mark.asyncio
async def test_status_unknown_when_lookup_fails():
    api = MagicMock()
    api.get_namespaced_custom_object = MagicMock(side_effect=Exception("boom"))
    runtime = ToolHiveKubernetesRuntime(namespace="toolhive-system", api=api)

    assert await runtime.status("x") == "unknown"
