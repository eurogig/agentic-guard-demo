"""ToolHive backend, HTTP API variant — talks to `thv serve`'s REST API
(`/api/v1beta/workloads`) instead of shelling out to a local `thv` binary.
This is the right mode when our own backend runs in its own container (as
it does under Docker Compose) and ToolHive runs as a sibling process. See
toolhive_cli_runtime.py for the mode used when our backend runs directly on
a host that already has ToolHive installed. app/mcp_runtime/factory.py
picks between them based on config (`settings.toolhive_mode`).

IMPORTANT — ToolHive itself must run natively on the host, NOT as a
container talking to the host's docker socket (Docker-outside-of-Docker).
This was tried and disproven via live testing: when `thv serve` runs
inside a container, its per-workload HTTP proxy binds to 127.0.0.1 of that
container's OWN network namespace only. Three separate access paths were
verified unreachable: the Compose-internal service DNS name (connection
refused — nothing listens on the container's external interface, only its
loopback), host.docker.internal (times out — Docker Desktop's host
forwarding doesn't reach into a nested container's private loopback), and
even a second container sharing that same network namespace directly via
`--network container:<id>` (also timed out). No sibling MCP workload
container publishes a reachable port either (`docker port` is blank for
every workload ToolHive creates) — the workload's actual HTTP entrypoint
is ToolHive's own in-process proxy, not something Docker's port-publishing
machinery is involved in at all.

Running `thv serve --host 0.0.0.0 --port 8080` directly on the host avoids
all of this: its proxy's 127.0.0.1 is then the real host loopback, which
Docker Desktop's host.docker.internal DOES reliably forward to (the same
long-established pattern used for e.g. reaching a host-run Postgres from a
container) — verified as the previous demo repo's working approach.
docker-compose.yml documents the one-line host setup command and points
TOOLHIVE_API_URL / TOOLHIVE_ENDPOINT_HOST_OVERRIDE at host.docker.internal
accordingly.

Two real bugs were caught during this investigation and are worth
recording since they weren't discoverable from the OpenAPI spec alone:

1. `GET /api/v1beta/workloads/{name}` (singular) returns the workload's
   stored *create-request config* (proxy_port as a bare int, no `url` or
   `status` field at all) — NOT the same live-status shape as list items.
   The rich shape with `url`/`status`/`proxy_mode` only exists on
   `GET /api/v1beta/workloads` (plural); `_wait_for_endpoint`/`status`
   below fetch the list and filter by name rather than hitting the
   single-item endpoint, which was silently always returning
   "unknown"/no-url before this fix.
2. `network_isolation: true` (our default) can land a workload in
   status=error rather than ever appearing — its egress-proxy sidecar
   needs a generated squid config bind-mounted from wherever `thv serve`
   itself runs. On a host-run ToolHive this resolves fine (the temp file
   is on the real host, visible to the real Docker daemon); it's only the
   containerized-ToolHive case above where that path breaks.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

import httpx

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


class ToolHiveApiError(RuntimeError):
    pass


def _build_permission_profile(spec: ServerSpec) -> Optional[dict[str, Any]]:
    """Volume mounts are expressed via the permission profile's `write`
    list as "host-path:container-path" strings (per the Profile schema's
    documented mount-declaration formats), not a separate top-level
    "volumes" field on the create request. A named profile (e.g. "none")
    with no custom mounts is passed through as-is."""
    if spec.volumes:
        return {"write": [f"{host}:{container}" for host, container in spec.volumes]}
    if spec.permission_profile:
        return {"name": spec.permission_profile}
    return None


class ToolHiveApiRuntime(ToolRuntime):
    def __init__(self, base_url: str, endpoint_host_override: str = ""):
        self._base_url = base_url.rstrip("/")
        # See config.py's toolhive_endpoint_host_override docstring — fixes
        # a real Docker-outside-of-Docker networking gap: ToolHive's
        # returned URLs use 127.0.0.1 meaning "the docker daemon's host",
        # not "this container," so our (also containerized) backend can't
        # reach them without this rewrite.
        self._endpoint_host_override = endpoint_host_override

    def _rewrite_endpoint_host(self, url: str) -> str:
        if not self._endpoint_host_override:
            return url
        parsed = urlparse(url)
        if parsed.hostname not in ("127.0.0.1", "localhost"):
            return url
        new_netloc = self._endpoint_host_override
        if parsed.port:
            new_netloc = f"{new_netloc}:{parsed.port}"
        return urlunparse(parsed._replace(netloc=new_netloc))

    @property
    def isolation_level(self) -> str:
        return "ToolHive: sandboxed container (network isolation + permission profile enforced by ToolHive)"

    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint:
        payload: dict[str, Any] = {
            "name": spec.name,
            "image": spec.image,
            "network_isolation": spec.network_isolation,
        }
        if spec.args:
            payload["cmd_arguments"] = spec.args
        profile = _build_permission_profile(spec)
        if profile:
            payload["permission_profile"] = profile

        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(f"{self._base_url}/api/v1beta/workloads", json=payload)
            if resp.status_code == 409:
                # Real observed scenario: our DB's runtime_handle can go
                # stale relative to what ToolHive actually has running
                # (e.g. the DB was reset, or a prior launch created the
                # workload but crashed before we recorded it) — treat
                # "already exists" as "already launched" and just fetch its
                # endpoint, rather than failing a retry that should recover.
                pass
            elif resp.status_code != 201:
                raise ToolHiveApiError(f"Failed to create workload {spec.name!r}: {resp.status_code} {resp.text}")

            return await self._wait_for_endpoint(client, spec.name)

    async def _find_workload(self, client: httpx.AsyncClient, name: str) -> Optional[dict[str, Any]]:
        # The list endpoint, not the single-item GET — see module docstring.
        resp = await client.get(f"{self._base_url}/api/v1beta/workloads")
        if resp.status_code != 200:
            return None
        for workload in resp.json().get("workloads", []):
            if workload.get("name") == name:
                return workload
        return None

    async def _wait_for_endpoint(self, client: httpx.AsyncClient, name: str) -> RuntimeEndpoint:
        last_status = "unknown"
        for _ in range(_POLL_ATTEMPTS):
            workload = await self._find_workload(client, name)
            if workload:
                last_status = workload.get("status", "unknown")
                url = workload.get("url") or ""
                if url:
                    proxy_mode = workload.get("proxy_mode") or "streamable-http"
                    transport = _PROXY_MODE_TO_TRANSPORT.get(proxy_mode, "streamable_http")
                    return RuntimeEndpoint(url=self._rewrite_endpoint_host(url), transport=transport, handle=name)
                if last_status == "error":
                    raise ToolHiveApiError(
                        f"ToolHive workload {name!r} failed to start: {workload.get('status_context', '(no detail)')}"
                    )
            await asyncio.sleep(_POLL_DELAY_SECONDS)
        raise ToolHiveApiError(
            f"ToolHive workload {name!r} never reported an endpoint URL (last status: {last_status})"
        )

    async def teardown(self, handle: str) -> None:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.delete(f"{self._base_url}/api/v1beta/workloads/{handle}")
            if resp.status_code not in (202, 404):
                raise ToolHiveApiError(f"Failed to delete workload {handle!r}: {resp.status_code} {resp.text}")

    async def status(self, handle: str) -> str:
        async with httpx.AsyncClient(timeout=15.0) as client:
            workload = await self._find_workload(client, handle)
            if workload is None:
                return "unknown"
            raw_status = workload.get("status", "")
            if raw_status == "running":
                return "running"
            if raw_status in ("stopped", "error"):
                return "stopped"
            return "unknown"
