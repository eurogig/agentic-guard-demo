"""Tool-execution backend abstraction — the configurable ToolHive-vs-Docker
(vs whatever comes later) layer. A `ToolServer` row picks a
`runtime_backend`; this ABC is what both concrete backends implement, kept
deliberately generic (image + args + volumes + an isolation *intent* flag,
not ToolHive- or Docker-specific fields) so adding Kubernetes Jobs or Podman
later is one more small class, not a rework of `ServerSpec`/`RuntimeEndpoint`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ServerSpec:
    name: str
    image: str
    args: list[str] = field(default_factory=list)
    # (host_path, container_path) — host_path MUST already be restricted to
    # TOOL_VOLUME_BASE_DIR by the caller (see routers/admin_tools.py); this
    # class does not re-validate it.
    volumes: list[tuple[str, str]] = field(default_factory=list)
    network_isolation: bool = True
    permission_profile: str | None = None  # ToolHive-specific concept; Docker impl logs a warning if set
    # Docker-only: ToolHive bridges stdio MCP servers to HTTP itself, so it
    # never needs these. Plain Docker mode has no such bridge — the image
    # must already speak HTTP/SSE MCP on this container port.
    container_port: int = 8000
    read_only_rootfs: bool = False


@dataclass
class RuntimeEndpoint:
    url: str
    transport: str  # "sse" | "streamable_http"
    handle: str  # opaque id needed for teardown (thv workload name / docker container id)


class ToolRuntime(ABC):
    @property
    @abstractmethod
    def isolation_level(self) -> str:
        """Human-readable string surfaced in the admin UI Tools tab so the
        weaker-isolation tradeoff of a given backend is always visible,
        not just documented somewhere the operator has to go looking for."""

    @abstractmethod
    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint: ...

    @abstractmethod
    async def teardown(self, handle: str) -> None: ...

    @abstractmethod
    async def status(self, handle: str) -> str: ...  # "running" | "stopped" | "unknown"
