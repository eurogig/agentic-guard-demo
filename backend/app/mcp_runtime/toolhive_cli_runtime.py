"""ToolHive backend, CLI variant — shells out to the `thv` binary (verified
against a real local ToolHive install: `thv run`, `thv status --format
json`, `thv rm`). ToolHive itself launches MCP servers as sandboxed
Docker/Podman containers (network isolation, permission profiles) and
bridges stdio-transport servers to an HTTP/SSE proxy — this class just
drives that CLI, it doesn't reimplement any of the sandboxing.

This is the right ToolHive integration mode when our own backend process
runs directly on a host that already has ToolHive installed (a developer
machine, or a demo box where an SE runs both natively) — see
toolhive_api_runtime.py for the mode used when our backend itself runs in
a container and needs to reach ToolHive as a separate service instead of
having its CLI available locally. app/mcp_runtime/factory.py picks between
them based on config.

All subprocess calls use `asyncio.create_subprocess_exec` with an argument
list — never `shell=True` or string interpolation — so there's no
command-injection surface even though `spec.name`/`spec.image`/volume paths
ultimately originate from admin input (validated further upstream in
routers/admin_tools.py, but defense in depth here costs nothing).

`launch()` treats `thv run`'s "already exists" error as "already launched"
and adopts the existing workload's endpoint rather than failing — our DB's
runtime_handle can go stale relative to what ToolHive actually has running
(e.g. after a DB reset/reseed), and ToolHive itself is the source of truth
for what's actually alive.

`_read_endpoint()` polls rather than checking status once -- a freshly
launched workload (especially one whose image needs a first-time pull) can
report status="starting" with no URL yet for a real, observed stretch of
wall-clock time. Mirrors toolhive_api_runtime.py's `_wait_for_endpoint()`,
which already handles the identical race for the HTTP-API backend.

`--transport` must be passed for a *raw image reference*, despite stdio
being ToolHive's documented default. Verified against ToolHive v0.46.0:
omitting it makes `thv run` start the container without attaching the
stdio bridge, so the MCP server reads EOF on stdin and exits 0
immediately, Docker restarts it, and the workload sits in status
"starting" forever while its ingress proxy answers HTTP 502. Nothing in
`thv status` names stdin as the cause -- the only visible symptom is a
workload that never reaches "running" (or, once adopted later, a stale
URL that hangs on connect). Adding `--transport stdio` takes the exact
same workload to "running" in ~9s.

It must equally NOT be passed when the image is a ToolHive *registry
name*, where the registry already records the server's transport and
ours would override it. `thv run --name x fetch` comes up
streamable-http and serves; `thv run --name x --transport stdio fetch`
reports "running" and times out on every request. Hence
`ServerSpec.transport=None` meaning "let ToolHive decide" rather than a
default this layer picks.

Real bug caught live, worth recording: ToolHive keeps reporting a
workload's *last-known* `url` even when `status` is "stopped" (observed:
a container killed 137/SIGKILL by Docker Desktop resource pressure days
earlier, "adopted" via the already-exists path above, its stale URL
handed back as if ready -- the actual connection then hangs/cancels since
nothing is listening on that port anymore). `_read_endpoint()` therefore
requires status=="running" before trusting a URL.

Recovering an adopted-but-dead workload takes two steps, in order:
`thv start` first, since it preserves the workload's original run config,
then -- if that fails or the workload is otherwise unusable -- `thv rm`
followed by a fresh `thv run` from the spec we were handed. The second
step is not hypothetical: ToolHive can retain a workload's name, status
and stale URL while having *lost its run config entirely* (observed
verbatim: "failed to load state for filesystem: run config not found"),
which makes `thv start` permanently impossible for that workload. Since
we hold the full ServerSpec, recreating is always available to us as a
last resort, and these MCP containers are stateless -- all persistent
state lives in mounted volumes, which `thv rm` does not touch.
"""

from __future__ import annotations

import asyncio
import json

from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec, ToolRuntime

_PROXY_MODE_TO_TRANSPORT = {
    "streamable-http": "streamable_http",
    "sse": "sse",
}
# 90s, not the 15s this used to be. Every cold start measured against a real
# ToolHive exceeded 15s -- a registry-name launch that had to pull its image
# took over 15s and came up healthy moments after we'd already given up. The
# old budget turned that into a spurious error whose retry then succeeded by
# adopting the now-running workload, i.e. the "click refresh twice and it
# works" flake. Erring long is cheap now that the Tools tab shows a pending
# state; erring short manufactures failures for workloads that are fine.
_POLL_ATTEMPTS = 180
_POLL_DELAY_SECONDS = 0.5
# Statuses meaning "exists, not running, won't recover by waiting". "unhealthy"
# belongs here with "stopped": ToolHive reports it for a workload whose proxy is
# up but whose container is gone or crash-looping, which is exactly the dead-but-
# still-listed state that keeps a stale URL in circulation.
_RECOVERABLE_DEAD_STATUSES = frozenset({"stopped", "unhealthy"})


class ToolHiveError(RuntimeError):
    pass


class WorkloadUnusableError(ToolHiveError):
    """The workload exists but cannot be brought to "running" -- `launch()`
    catches this specific case to recreate it. A subclass so every existing
    `except ToolHiveError` caller keeps behaving exactly as before."""


def _endpoint_from_status(name: str, data: dict) -> RuntimeEndpoint | None:
    """A workload's endpoint from one `thv status --format json` payload, or
    None if it isn't serving. Requires status=="running" and not merely a
    non-empty url: ToolHive keeps reporting a dead workload's last-known url."""
    url = data.get("url") or ""
    if not url or (data.get("status") or "") != "running":
        return None
    proxy_mode = data.get("proxy_mode") or data.get("transport") or "streamable-http"
    return RuntimeEndpoint(
        url=url,
        transport=_PROXY_MODE_TO_TRANSPORT.get(proxy_mode, "streamable_http"),
        handle=name,
    )


async def _run(*args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        "thv", *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    stdout, stderr = await proc.communicate()
    return proc.returncode or 0, stdout.decode(errors="replace"), stderr.decode(errors="replace")


class ToolHiveCliRuntime(ToolRuntime):
    @property
    def isolation_level(self) -> str:
        return "ToolHive: sandboxed container (network isolation + permission profile enforced by ToolHive)"

    @staticmethod
    def _run_args(spec: ServerSpec) -> list[str]:
        args = ["run", "--name", spec.name]
        if spec.transport:
            args += ["--transport", spec.transport]
        if spec.transport and spec.transport != "stdio":
            # Where ToolHive should forward to inside the container. Meaningless
            # for stdio (it owns both ends of that bridge) and rejected as such,
            # but required for an image already serving MCP over HTTP -- without
            # it ToolHive proxies to the wrong port and every request hangs.
            args += ["--target-port", str(spec.container_port)]
        if not spec.network_isolation:
            args.append("--isolate-network=false")
        if spec.permission_profile:
            args += ["--permission-profile", spec.permission_profile]
        for host_path, container_path in spec.volumes:
            args += ["--volume", f"{host_path}:{container_path}"]
        args.append(spec.image)
        if spec.args:
            args.append("--")
            args += spec.args
        return args

    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint:
        args = self._run_args(spec)

        code, _out, err = await _run(*args)
        if code != 0 and "already exists" not in err.lower():
            raise ToolHiveError(f"`thv run` failed for {spec.name!r}: {err.strip()}")
        # code != 0 and "already exists" in err.lower(): our DB's runtime_handle
        # can go stale relative to what ToolHive actually has running (e.g. the
        # DB was reset/reseeded, or a prior launch created the workload but
        # crashed before we recorded it) -- treat "already exists" as "already
        # launched" and adopt its endpoint, mirroring toolhive_api_runtime.py's
        # identical handling of HTTP 409 from the same underlying scenario.

        try:
            return await self._read_endpoint(spec.name)
        except WorkloadUnusableError:
            # We adopted a workload ToolHive can't bring back up. Recreating is
            # strictly better than surfacing the failure: the admin's only
            # remedy would be these same two commands, and leaving the corpse in
            # place means every later launch re-adopts it and fails identically.
            await self.teardown(spec.name)
            code, _out, err = await _run(*args)
            if code != 0:
                raise ToolHiveError(
                    f"`thv run` failed for {spec.name!r} while recreating an unusable workload: {err.strip()}"
                ) from None
            return await self._read_endpoint(spec.name)

    async def _read_endpoint(self, name: str) -> RuntimeEndpoint:
        last_status = "unknown"
        restart_attempted = False
        for attempt in range(_POLL_ATTEMPTS):
            code, out, err = await _run("status", name, "--format", "json")
            if code != 0:
                raise ToolHiveError(f"`thv status` failed for {name!r}: {err.strip()}")
            data = json.loads(out)
            last_status = data.get("status") or "unknown"
            endpoint = _endpoint_from_status(name, data)
            if endpoint is not None:
                return endpoint
            if last_status == "error":
                raise WorkloadUnusableError(f"ToolHive workload {name!r} failed to start (status: error)")
            if last_status in _RECOVERABLE_DEAD_STATUSES and not restart_attempted:
                restart_attempted = True
                start_code, _start_out, start_err = await _run("start", name)
                if start_code != 0:
                    raise WorkloadUnusableError(
                        f"ToolHive workload {name!r} was {last_status} and `thv start` failed: {start_err.strip()}"
                    )
                continue  # re-check status immediately rather than sleeping first
            if attempt < _POLL_ATTEMPTS - 1:
                await asyncio.sleep(_POLL_DELAY_SECONDS)

        message = f"ToolHive workload {name!r} never reported a running endpoint (last status: {last_status})"
        # Exhausting the poll budget while still "starting" is just slow (a
        # first-time image pull) -- that must stay a plain error, or a caller
        # would tear down and recreate a workload that was about to come up,
        # restarting the pull from zero. Any other terminal status means it
        # genuinely isn't coming back on its own.
        if last_status in _RECOVERABLE_DEAD_STATUSES:
            raise WorkloadUnusableError(message)
        raise ToolHiveError(message)

    async def teardown(self, handle: str) -> None:
        code, _out, err = await _run("rm", handle)
        if code != 0 and "not found" not in err.lower():
            raise ToolHiveError(f"`thv rm` failed for {handle!r}: {err.strip()}")

    async def resolve_endpoint(self, handle: str) -> RuntimeEndpoint | None:
        """One status read, no polling and no restart attempt -- this is the
        hot path (every tool call re-resolves), and anything not already running
        is `launch()`'s problem, not ours."""
        code, out, _err = await _run("status", handle, "--format", "json")
        if code != 0:
            return None
        try:
            return _endpoint_from_status(handle, json.loads(out))
        except json.JSONDecodeError:
            return None

    async def status(self, handle: str) -> str:
        code, out, _err = await _run("status", handle, "--format", "json")
        if code != 0:
            return "unknown"
        try:
            data = json.loads(out)
        except json.JSONDecodeError:
            return "unknown"
        raw_status = data.get("status", "")
        if raw_status == "running":
            return "running"
        if raw_status in ("stopped", "error"):
            return "stopped"
        return "unknown"
