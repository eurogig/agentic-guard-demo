"""ToolHive backend, HTTP API variant — talks to `thv serve`'s REST API
(`/api/v1beta/workloads`) instead of shelling out to a local `thv` binary.
This is the right mode when our own backend runs in its own container (as
it does under Docker Compose) and ToolHive runs as a sibling service —
verified against `cp-guard-k8s`'s proven pattern of ToolHive running
independently of the app it serves. See toolhive_cli_runtime.py for the
mode used when our backend runs directly on a host that already has
ToolHive installed. app/mcp_runtime/factory.py picks between them based on
config (`settings.toolhive_mode`).

Request/response shapes here were built from ToolHive's real OpenAPI spec
and observed live `GET /api/v1beta/workloads` responses (read-only
inspection) — NOT exercised end to end with a live create/delete cycle,
deliberately, since the only ToolHive instance available during
development was a real machine's daily-use installation with real
workloads already running on it. Verify a full launch/teardown cycle
against a real (ideally throwaway/dev) ToolHive instance before relying on
this in a live demo.

Workload creation is asynchronous (POST returns 201 with just
{name, port}, not full endpoint details) — `_wait_for_endpoint` polls
`GET /workloads/{name}` until the URL is populated, mirroring the CLI
variant's launch-then-status pattern.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

import httpx

from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec, ToolRuntime

_PROXY_MODE_TO_TRANSPORT = {
    "streamable-http": "streamable_http",
    "sse": "sse",
}
_POLL_ATTEMPTS = 30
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
    def __init__(self, base_url: str):
        self._base_url = base_url.rstrip("/")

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
            if resp.status_code != 201:
                raise ToolHiveApiError(f"Failed to create workload {spec.name!r}: {resp.status_code} {resp.text}")

            return await self._wait_for_endpoint(client, spec.name)

    async def _wait_for_endpoint(self, client: httpx.AsyncClient, name: str) -> RuntimeEndpoint:
        last_status = "unknown"
        for _ in range(_POLL_ATTEMPTS):
            resp = await client.get(f"{self._base_url}/api/v1beta/workloads/{name}")
            if resp.status_code == 200:
                data = resp.json()
                last_status = data.get("status", "unknown")
                url = data.get("url") or ""
                if url:
                    proxy_mode = data.get("proxy_mode") or "streamable-http"
                    transport = _PROXY_MODE_TO_TRANSPORT.get(proxy_mode, "streamable_http")
                    return RuntimeEndpoint(url=url, transport=transport, handle=name)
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
            resp = await client.get(f"{self._base_url}/api/v1beta/workloads/{handle}")
            if resp.status_code != 200:
                return "unknown"
            raw_status = resp.json().get("status", "")
            if raw_status == "running":
                return "running"
            if raw_status in ("stopped", "error"):
                return "stopped"
            return "unknown"
