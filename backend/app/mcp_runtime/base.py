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
    # How the *image* speaks MCP, which is what ToolHive needs to know to
    # bridge it: "stdio", "streamable-http" or "sse".
    #
    # None means "don't pass --transport, let ToolHive work it out", and is
    # the right answer whenever the image is given as a ToolHive registry
    # name (`fetch`, `io.github.stacklok/fetch`) -- the registry records each
    # server's transport, and passing our own overrides that with something
    # likely wrong. Verified: `thv run --name x fetch` comes up
    # streamable-http and serves, while `thv run --name x --transport stdio
    # fetch` reports "running" and times out on every request.
    #
    # A raw image reference has no such metadata, so it MUST set this --
    # ToolHive has nothing to infer from and won't attach the stdio bridge.
    # ToolHive-only: the Docker backend has no bridge and always assumes HTTP.
    transport: str | None = None
    # The port the image itself serves MCP on. Plain Docker mode always needs
    # it (no bridge — the image must already speak HTTP/SSE MCP there), and so
    # does ToolHive for any non-stdio `transport`, where it becomes
    # `--target-port`. Only a stdio image makes it irrelevant, since then
    # ToolHive owns both ends of the bridge.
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

    async def resolve_endpoint(self, handle: str) -> "RuntimeEndpoint | None":
        """Where an already-launched workload is reachable *right now*, or None
        if this backend can't say (the caller then falls back to the endpoint it
        recorded at launch time).

        Not every backend needs to override this: a Docker container's endpoint
        is fixed by its published port and a Kubernetes Service's by its DNS
        name, so a recorded URL stays valid for as long as the workload does.
        ToolHive is the exception that makes this method necessary -- it picks a
        fresh random proxy port every time a workload is created, so a URL
        recorded before a restart or recreate silently points at nothing.
        """
        return None
