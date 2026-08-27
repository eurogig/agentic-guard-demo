"""Tool servers registered for the agent loop to call via MCP.

Fixes two old-app flaws:
- SSRF: arbitrary URLs could be registered as tool endpoints with no
  allow-list. Here, only `runtime_backend="external"` even has a URL field
  (`allowed_endpoint`), and it's validated against
  `app.security.url_allowlist` at write time in the router, not just
  trusted blindly. Launched servers (toolhive/docker) have no
  client-supplied URL at all — the runtime computes the endpoint itself.
- Misleading "mcp" vs "http" type that both secretly used the same
  transport: `transport` here is explicit and always MCP-shaped
  (stdio_launched / http / sse), no cosmetic-only distinction.
"""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin, utcnow


class ToolServer(Base, TimestampMixin):
    __tablename__ = "tool_servers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    transport: Mapped[str] = mapped_column(String(16), nullable=False)  # "sse" | "streamable_http"
    runtime_backend: Mapped[str] = mapped_column(String(16), nullable=False)  # "toolhive"|"docker"|"external"
    # Launch spec for toolhive/docker backends (image, args, volumes, isolation intent) — see
    # app.mcp_runtime.base.ServerSpec. Never a client-supplied endpoint URL.
    launch_spec_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    # Only meaningful (and only usable) when runtime_backend == "external"; validated
    # against the SSRF allow-list at write time, not just at call time.
    allowed_endpoint: Mapped[str] = mapped_column(String(500), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Populated once the runtime launches the server; opaque handle needed for teardown
    # (thv workload name / docker container id) and the live endpoint URL.
    runtime_handle: Mapped[str] = mapped_column(String(255), nullable=True)
    live_endpoint: Mapped[str] = mapped_column(String(500), nullable=True)


class ToolCapability(Base):
    __tablename__ = "tool_capabilities"
    __table_args__ = (UniqueConstraint("tool_server_id", "tool_name", name="uq_tool_capabilities_server_tool"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tool_server_id: Mapped[int] = mapped_column(Integer, ForeignKey("tool_servers.id", ondelete="CASCADE"), index=True)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), default="", nullable=False)
    input_schema_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    last_discovered_at: Mapped[object] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
