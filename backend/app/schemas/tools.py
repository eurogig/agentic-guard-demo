from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ToolServerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    runtime_backend: str  # "toolhive" | "docker" | "external"
    transport: str = "streamable_http"  # required as-is for "external"; overwritten on launch otherwise
    enabled: bool = True

    # runtime_backend in {"toolhive", "docker"}
    image: str = ""
    # How the *image* speaks MCP -- distinct from `transport` above, which is
    # how we reach the proxy ToolHive puts in front of it. None means "let
    # ToolHive decide", which is correct for a registry name (the registry
    # records it) and wrong for a raw image (nothing to infer from).
    launch_transport: str | None = None
    args: list[str] = []
    volumes: list[tuple[str, str]] = []  # (host_path, container_path); host_path must be under TOOL_VOLUME_BASE_DIR
    network_isolation: bool = True
    permission_profile: str | None = None
    container_port: int = 8000
    read_only_rootfs: bool = False

    # runtime_backend == "external"
    allowed_endpoint: str | None = None


class ToolCapabilityOut(BaseModel):
    tool_name: str
    description: str
    input_schema_json: dict


class ToolServerOut(BaseModel):
    id: int
    name: str
    transport: str
    runtime_backend: str
    enabled: bool
    isolation_level: str
    live_endpoint: str | None
    capabilities: list[ToolCapabilityOut] = []
    # When capabilities were last (re-)discovered -- every capability from
    # the same refresh shares this timestamp (discover_capabilities()
    # replaces the whole set each time), so it doubles as "descriptions were
    # screened by TOOL_DEFINITION as of this time." None means never
    # refreshed yet (no capabilities discovered at all).
    last_scanned_at: datetime | None = None
