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
            return 0, json.dumps({"status": "running", "url": _local("127.0.0.1:9999/mcp"), "proxy_mode": "streamable-http"}), ""
        raise AssertionError(f"unexpected thv subcommand: {args}")

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)

    runtime = ToolHiveCliRuntime()
    spec = ServerSpec(
        name="filesystem",
        image="mcp/filesystem:latest",
        transport="stdio",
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
        "--transport",
        "stdio",
        "--permission-profile",
        "none",
        "--volume",
        "/host/dir:/data",
        "mcp/filesystem:latest",
        "--",
        "/data",
    )


@pytest.mark.asyncio
async def test_launch_forwards_a_target_port_only_for_http_native_images(monkeypatch):
    """gofetch and friends already serve MCP over HTTP on their own port --
    ToolHive has to be told which one or it proxies to the wrong place and
    every request times out while the workload still reports "running".
    stdio images must NOT get the flag; ToolHive owns both ends there."""
    seen = {}

    async def fake_run(*args):
        if args[0] == "run":
            seen[args[2]] = args  # keyed by workload name
            return 0, "", ""
        return 0, json.dumps({"status": "running", "url": _local("x/mcp"), "proxy_mode": "streamable-http"}), ""

    monkeypatch.setattr("app.mcp_runtime.toolhive_cli_runtime._run", fake_run)
    runtime = ToolHiveCliRuntime()

    await runtime.launch(
        ServerSpec(name="http-native", image="img", transport="streamable-http", container_port=8080)
    )
    await runtime.launch(ServerSpec(name="stdio-server", image="img", transport="stdio", container_port=8000))
    await runtime.launch(ServerSpec(name="registry-name", image="fetch", container_port=8000))

    http_args = seen["http-native"]
    assert "--transport" in http_args and http_args[http_args.index("--transport") + 1] == "streamable-http"
    assert "--target-port" in http_args and http_args[http_args.index("--target-port") + 1] == "8080"

    stdio_args = seen["stdio-server"]
    assert stdio_args[stdio_args.index("--transport") + 1] == "stdio"
    assert "--target-port" not in stdio_args

    # An unset transport means the image is a ToolHive registry name, whose
    # transport the registry already knows -- passing ours would override it
    # with something likely wrong.
    registry_args = seen["registry-name"]
    assert "--transport" not in registry_args
    assert "--target-port" not in registry_args


@pytest.mark.asyncio
async def test_launch_passes_isolate_network_false_only_when_disabled(monkeypatch):
    seen = {}

    async def fake_run(*args):
        if args[0] == "run":
            seen["run_args"] = args
            return 0, "", ""
        return 0, json.dumps({"status": "running", "url": _local("x/mcp"), "proxy_mode": "streamable-http"}), ""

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
            return 0, json.dumps({"status": "running", "url": _local("127.0.0.1:27310/mcp"), "proxy_mode": "streamable-http"}), ""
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
        return 0, json.dumps({"status": "running", "url": _local("127.0.0.1:9999/mcp"), "proxy_mode": "streamable-http"}), ""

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
    with pytest.raises(ToolHiveError, match="never reported a running endpoint"):
        await runtime.launch(ServerSpec(name="customers", image="img"))


@pytest.mark.asyncio
async def test_launch_raises_immediately_on_error_status(monkeypatch):
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    status_calls = 0

    async def fake_run(*args):
        nonlocal status_calls
        if args[0] in ("run", "rm"):
            return 0, "", ""
        status_calls += 1
        return 0, json.dumps({"status": "error"}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="failed to start"):
        await runtime.launch(ServerSpec(name="customers", image="img"))
    # Once per attempt and no more: ToolHive reporting "error" is terminal, so
    # there's nothing to wait for. (Two attempts, not one, because "error" is an
    # unusable workload -- launch recreates it once before giving up.)
    assert status_calls == 2


@pytest.mark.asyncio
async def test_launch_restarts_a_stopped_workload_instead_of_trusting_its_stale_url(monkeypatch):
    """The bug this guards against, observed live: ToolHive keeps reporting a
    dead workload's last-known `url`. Adopting it hands back a port nothing is
    listening on, and the MCP connect then hangs until it's cancelled."""
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    calls = []
    stale = _local("127.0.0.1:55396/mcp")
    fresh = _local("127.0.0.1:55401/mcp")

    async def fake_run(*args):
        calls.append(args)
        if args[0] == "run":
            return 1, "", "Error: workload with name 'filesystem' already exists"
        if args[0] == "start":
            return 0, "", ""
        if args[0] == "status":
            started = any(c[0] == "start" for c in calls)
            if not started:
                # Dead container, but thv still serves the URL it had when it died.
                return 0, json.dumps({"status": "stopped", "url": stale, "proxy_mode": "streamable-http"}), ""
            return 0, json.dumps({"status": "running", "url": fresh, "proxy_mode": "streamable-http"}), ""
        raise AssertionError(f"unexpected thv subcommand: {args}")

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    endpoint = await runtime.launch(ServerSpec(name="filesystem", image="mcp/filesystem:latest"))

    assert endpoint.url == fresh, "must not adopt the stale URL of a stopped workload"
    assert ("start", "filesystem") in calls


@pytest.mark.asyncio
async def test_launch_recreates_a_workload_that_start_cannot_revive(monkeypatch):
    """ToolHive can keep a workload's name, status and stale URL while having
    lost its run config ("run config not found: filesystem"), which makes
    `thv start` permanently impossible. Recreating from the spec is the only
    way out, and we always hold the spec."""
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    calls = []
    fresh = _local("127.0.0.1:60643/mcp")

    async def fake_run(*args):
        calls.append(args)
        recreated = ("rm", "filesystem") in calls
        if args[0] == "run":
            if recreated:
                return 0, "", ""
            return 1, "", "Error: workload with name 'filesystem' already exists"
        if args[0] == "start":
            return 1, "", "failed to load state for filesystem: run config not found: filesystem"
        if args[0] == "rm":
            return 0, "", ""
        if args[0] == "status":
            if recreated:
                return 0, json.dumps({"status": "running", "url": fresh, "proxy_mode": "streamable-http"}), ""
            return 0, json.dumps({"status": "stopped", "url": _local("127.0.0.1:55396/mcp")}), ""
        raise AssertionError(f"unexpected thv subcommand: {args}")

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    endpoint = await runtime.launch(ServerSpec(name="filesystem", image="mcp/filesystem:1.0.2"))

    assert endpoint.url == fresh
    verbs = [c[0] for c in calls]
    # start is tried before rm: it preserves the original run config, so it's
    # the cheaper fix whenever ToolHive still has one.
    assert verbs.index("start") < verbs.index("rm") < len(verbs) - 1
    assert verbs.count("run") == 2


@pytest.mark.asyncio
async def test_launch_does_not_recreate_a_workload_that_is_merely_slow_to_start(monkeypatch):
    """A workload stuck in "starting" is usually a first-time image pull.
    Tearing that down would restart the pull from zero, so exhausting the
    poll budget in "starting" must stay a plain failure."""
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)
    monkeypatch.setattr(cli_runtime_module, "_POLL_ATTEMPTS", 2)
    calls = []

    async def fake_run(*args):
        calls.append(args)
        if args[0] == "run":
            return 0, "", ""
        return 0, json.dumps({"status": "starting"}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="last status: starting"):
        await runtime.launch(ServerSpec(name="customers", image="img"))

    assert [c[0] for c in calls].count("rm") == 0
    assert [c[0] for c in calls].count("run") == 1


@pytest.mark.asyncio
async def test_launch_raises_when_starting_a_stopped_workload_fails(monkeypatch):
    import app.mcp_runtime.toolhive_cli_runtime as cli_runtime_module

    monkeypatch.setattr(cli_runtime_module, "_POLL_DELAY_SECONDS", 0)

    async def fake_run(*args):
        if args[0] == "run":
            return 0, "", ""
        if args[0] == "start":
            return 1, "", "no space left on device"
        return 0, json.dumps({"status": "stopped", "url": _local("127.0.0.1:55396/mcp")}), ""

    monkeypatch.setattr(cli_runtime_module, "_run", fake_run)
    runtime = ToolHiveCliRuntime()
    with pytest.raises(ToolHiveError, match="no space left on device"):
        await runtime.launch(ServerSpec(name="filesystem", image="img"))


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
