"""Plain Docker backend — the "convenience mode, weaker isolation" option
requested alongside ToolHive. Two real (documented, not hidden) differences
from ToolHive, not just "less sandboxed":

1. Isolation: ToolHive enforces network isolation + a permission profile by
   default. This backend only gets an isolated network when
   `spec.network_isolation` is set, by attaching the container to a
   Docker `internal=True` network (blocks outbound internet from the
   container; host<->container access over the published port still works
   via Docker's NAT, so we can still reach the MCP endpoint). No permission
   profile concept exists in plain Docker — `spec.permission_profile` is
   accepted but ignored with a warning.
2. Transport bridging: ToolHive bridges stdio-transport MCP servers to
   HTTP/SSE itself. Plain Docker has no such bridge — the image must
   already serve MCP over HTTP/SSE on `spec.container_port` directly.

`isolation_level` always reports this plainly so the admin UI can badge it
per tool server, per the "Docker convenience mode — weaker isolation than
ToolHive" requirement.
"""

from __future__ import annotations

import logging

from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec, ToolRuntime

logger = logging.getLogger(__name__)

_ISOLATED_NETWORK_NAME = "agentic-guard-isolated"


class DockerRuntimeError(RuntimeError):
    pass


class DockerRuntime(ToolRuntime):
    def __init__(self):
        import docker

        self._client = docker.from_env()

    @property
    def isolation_level(self) -> str:
        return (
            "Docker: convenience mode — no permission-profile enforcement; network isolation only "
            "if explicitly requested, and weaker than ToolHive's sandboxing even then. Do not use "
            "for untrusted MCP servers in a shared environment."
        )

    def _ensure_isolated_network(self):
        try:
            return self._client.networks.get(_ISOLATED_NETWORK_NAME)
        except Exception:  # noqa: BLE001 — docker.errors.NotFound, but avoid a hard dep on its exact type here
            return self._client.networks.create(_ISOLATED_NETWORK_NAME, driver="bridge", internal=True)

    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint:
        if spec.permission_profile:
            logger.warning(
                "ServerSpec.permission_profile=%r is ignored by DockerRuntime (no such concept in plain "
                "Docker) — use runtime_backend='toolhive' if permission profiles are required.",
                spec.permission_profile,
            )

        volumes = {host: {"bind": container, "mode": "rw"} for host, container in spec.volumes}
        network = None
        if spec.network_isolation:
            network = self._ensure_isolated_network()

        container = self._client.containers.run(
            spec.image,
            command=spec.args or None,
            name=spec.name,
            detach=True,
            ports={f"{spec.container_port}/tcp": None},  # let Docker assign a free host port
            volumes=volumes,
            read_only=spec.read_only_rootfs,
            network=network.name if network else None,
        )
        container.reload()
        host_port = self._extract_host_port(container, spec.container_port)
        url = f"http://127.0.0.1:{host_port}/mcp"
        # Plain Docker mode assumes streamable-http; a server that only
        # speaks SSE would need transport recorded explicitly on the
        # ToolServer row instead (see routers/admin_tools.py).
        return RuntimeEndpoint(url=url, transport="streamable_http", handle=container.id)

    @staticmethod
    def _extract_host_port(container, container_port: int) -> int:
        port_bindings = container.attrs.get("NetworkSettings", {}).get("Ports", {})
        bindings = port_bindings.get(f"{container_port}/tcp")
        if not bindings:
            raise DockerRuntimeError(f"Container {container.name!r} did not publish port {container_port}/tcp")
        return int(bindings[0]["HostPort"])

    async def teardown(self, handle: str) -> None:
        import docker.errors

        try:
            container = self._client.containers.get(handle)
        except docker.errors.NotFound:
            return
        container.stop(timeout=5)
        container.remove(force=True)

    async def status(self, handle: str) -> str:
        import docker.errors

        try:
            container = self._client.containers.get(handle)
        except docker.errors.NotFound:
            return "unknown"
        container.reload()
        if container.status == "running":
            return "running"
        if container.status in ("exited", "dead"):
            return "stopped"
        return "unknown"
