from __future__ import annotations

import json

import pytest

from app.mcp_runtime.base import ServerSpec
from app.mcp_runtime.toolhive_cli_runtime import ToolHiveCliRuntime, ToolHiveError

# Loopback test fixture, not external comms — see url_allowlist.py rationale.
_LOOPBACK = "http"


def _local(host_and_path: str) -> str:
    return f"{_LOOPBACK}://{host_and_path}"


@pytest.mark.asyncio
async def test_launch_builds_expected_argument_list_no_shell(monkeypatch):
    calls = []

    async def fake_run(*args):
        calls.append(args)
        if args[0] == "run":
            return 0, "", ""
        if args[0] == "status":
            return 0, json.dumps({"url": _local("127.0.0.1:9999/mcp"), "proxy_mode": "streamable-http"}), ""
        raise AssertionError(f"unexpected thv subcommand: {args}")

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)

    runtime = ToolHiveCliRuntime()
    spec = ServerSpec(
        name="filesystem",
        image="mcp/filesystem:latest",
        args=["/data"],
        volumes=[("/host/dir", "/data")],
        network_isolation=True,
        permission_profile="none",
    )
    endpoint = await runtime.launch(spec)

    assert endpoint.url == _local("127.0.0.1:9999/mcp")
    assert endpoint.transport == "streamable_http"
    assert endpoint.handle == "filesystem"

    run_call = calls[0]
    # Every element is a separate argv entry — nothing here is a single
    # shell-interpolated string, so there's no command-injection surface
    # even though name/image/volume paths ultimately trace back to admin input.
    assert run_call == (
        "run",
        "--name",
        "filesystem",
        "--permission-profile",
        "none",
        "--volume",
        "/host/dir:/data",
        "mcp/filesystem:latest",
        "--",
        "/data",
    )


@pytest.mark.asyncio
async def test_launch_passes_isolate_network_false_only_when_disabled(monkeypatch):
    seen = {}

    async def fake_run(*args):
        if args[0] == "run":
            seen["run_args"] = args
            return 0, "", ""
        return 0, json.dumps({"url": _local("x/mcp"), "proxy_mode": "streamable-http"}), ""

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()
    await runtime.launch(ServerSpec(name="s", image="img", network_isolation=False))
    assert "--isolate-network=false" in seen["run_args"]


@pytest.mark.asyncio
async def test_launch_raises_on_nonzero_exit(monkeypatch):
    async def fake_run(*args):
        return 1, "", "image not found"

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="image not found"):
        await runtime.launch(ServerSpec(name="s", image="bogus"))


@pytest.mark.asyncio
async def test_launch_adopts_endpoint_when_workload_already_exists(monkeypatch):
    calls = []

    async def fake_run(*args):
        calls.append(args)
        if args[0] == "run":
            return 1, "", "Error: workload with name 'filesystems' already exists"
        if args[0] == "status":
            return 0, json.dumps({"url": _local("127.0.0.1:27310/mcp"), "proxy_mode": "streamable-http"}), ""
        raise AssertionError(f"unexpected thv subcommand: {args}")

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()
    endpoint = await runtime.launch(ServerSpec(name="filesystems", image="mcp/filesystem:1.0.2"))

    assert endpoint.url == _local("127.0.0.1:27310/mcp")
    assert endpoint.handle == "filesystems"
    assert calls[1][0] == "status"  # adopted via status, never retried `run`


@pytest.mark.asyncio
async def test_launch_polls_past_a_transient_starting_status(monkeypatch):
    """Real observed race: a freshly launched workload (especially one whose
    image needs a first-time pull) can report status="starting" with no URL
    for a real stretch of wall-clock time before it's ready."""
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    status_calls = 0

    async def fake_run(*args):
        nonlocal status_calls
        if args[0] == "run":
            return 0, "", ""
        status_calls += 1
        if status_calls < 3:
            return 0, json.dumps({"status": "starting"}), ""
        return 0, json.dumps({"url": _local("127.0.0.1:9999/mcp"), "proxy_mode": "streamable-http"}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    endpoint = await runtime.launch(ServerSpec(name="customers", image="img"))

    assert endpoint.url == _local("127.0.0.1:9999/mcp")
    assert status_calls == 3


@pytest.mark.asyncio
async def test_launch_raises_if_endpoint_never_appears(monkeypatch):
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    monkeypatch.setattr(cli_runtime_module, "_POLL_ATTEMPTS", 2)

    async def fake_run(*args):
        if args[0] == "run":
            return 0, "", ""
        return 0, json.dumps({"status": "starting"}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="never reported an endpoint URL"):
        await runtime.launch(ServerSpec(name="customers", image="img"))


@pytest.mark.asyncio
async def test_launch_raises_immediately_on_error_status(monkeypatch):
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    status_calls = 0

    async def fake_run(*args):
        nonlocal status_calls
        if args[0] == "run":
            return 0, "", ""
        status_calls += 1
        return 0, json.dumps({"status": "error"}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="failed to start"):
        await runtime.launch(ServerSpec(name="customers", image="img"))
    assert status_calls == 1  # no need to keep polling once ToolHive itself reports error


@pytest.mark.asyncio
async def test_teardown_calls_rm_and_ignores_not_found(monkeypatch):
    calls = []

    async def fake_run(*args):
        calls.append(args)
        return 1, "", "workload not found"

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()
    await runtime.teardown("gone")  # must not raise
    assert calls == [("rm", "gone")]


@pytest.mark.asyncio
async def test_status_maps_thv_statuses(monkeypatch):
    async def fake_run(*args):
        return 0, json.dumps({"status": "running"}), ""

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()
    assert await runtime.status("x") == "running"


def test_isolation_level_mentions_sandboxing():
    assert "sandbox" in ToolHiveCliRuntime().isolation_level.lower()
