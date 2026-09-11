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
"""

from __future__ import annotations

import asyncio
import json

from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec, ToolRuntime

_PROXY_MODE_TO_TRANSPORT = {
    "streamable-http": "streamable_http",
    "sse": "sse",
}
_POLL_ATTEMPTS = 30
_POLL_DELAY_SECONDS = 0.5


class ToolHiveError(RuntimeError):
    pass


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

    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint:
        args = ["run", "--name", spec.name]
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

        code, _out, err = await _run(*args)
        if code != 0 and "already exists" not in err.lower():
            raise ToolHiveError(f"`thv run` failed for {spec.name!r}: {err.strip()}")
        # code != 0 and "already exists" in err.lower(): our DB's runtime_handle
        # can go stale relative to what ToolHive actually has running (e.g. the
        # DB was reset/reseeded, or a prior launch created the workload but
        # crashed before we recorded it) -- treat "already exists" as "already
        # launched" and adopt its endpoint, mirroring toolhive_api_runtime.py's
        # identical handling of HTTP 409 from the same underlying scenario.

        return await self._read_endpoint(spec.name)

    async def _read_endpoint(self, name: str) -> RuntimeEndpoint:
        last_status = "unknown"
        for attempt in range(_POLL_ATTEMPTS):
            code, out, err = await _run("status", name, "--format", "json")
            if code != 0:
                raise ToolHiveError(f"`thv status` failed for {name!r}: {err.strip()}")
            data = json.loads(out)
            last_status = data.get("status") or "unknown"
            url = data.get("url") or ""
            if url:
                proxy_mode = data.get("proxy_mode") or data.get("transport") or "streamable-http"
                transport = _PROXY_MODE_TO_TRANSPORT.get(proxy_mode, "streamable_http")
                return RuntimeEndpoint(url=url, transport=transport, handle=name)
            if last_status == "error":
                raise ToolHiveError(f"ToolHive workload {name!r} failed to start (status: error)")
            if attempt < _POLL_ATTEMPTS - 1:
                await asyncio.sleep(_POLL_DELAY_SECONDS)
        raise ToolHiveError(f"ToolHive workload {name!r} never reported an endpoint URL (last status: {last_status})")

    async def teardown(self, handle: str) -> None:
        code, _out, err = await _run("rm", handle)
        if code != 0 and "not found" not in err.lower():
            raise ToolHiveError(f"`thv rm` failed for {handle!r}: {err.strip()}")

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
