"""Ties together tool_servers (DB) + ToolRuntime (launch backend) + McpConnection
(official SDK client) into what the agent loop actually needs: a list of
`ToolSpec`s to hand the LLM, and a single callable to execute a tool call by
name.

Connects fresh per discovery/call rather than pooling long-lived sessions —
simpler and correct for demo scale; the old app's "keep a background SSE
thread open" approach was itself a source of fragility (see mcp.py's
heuristic reconnect logic), so this trades a little latency per call for a
lot less state to get wrong. Revisit with a small connection pool if demo
tool-call volume ever makes that latency noticeable.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.db.models.tools import ToolCapability, ToolServer
from app.guardrails.base import CheckPoint
from app.guardrails.service import run as guardrail_run
from app.llm.base import ToolCall, ToolSpec
from app.logging_config import get_logger
from app.mcp_client.client import McpConnection
from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec
from app.mcp_runtime.factory import get_tool_runtime

logger = get_logger()


class ToolNotFoundError(RuntimeError):
    pass


def _server_spec_from_row(server: ToolServer) -> ServerSpec:
    spec = dict(server.launch_spec_json or {})
    volumes = [tuple(v) for v in spec.get("volumes", [])]
    return ServerSpec(
        name=server.name,
        image=spec.get("image", ""),
        args=spec.get("args", []),
        volumes=volumes,
        network_isolation=spec.get("network_isolation", True),
        permission_profile=spec.get("permission_profile"),
        container_port=spec.get("container_port", 8000),
        read_only_rootfs=spec.get("read_only_rootfs", False),
    )


async def ensure_launched(db: Session, server: ToolServer) -> RuntimeEndpoint:
    """Returns a live endpoint for `server`, launching it via the
    configured runtime backend if it isn't already running (or reusing the
    previously recorded endpoint if it still reports "running")."""
    if server.runtime_backend == "external":
        if not server.allowed_endpoint:
            raise ToolNotFoundError(f"Tool server {server.name!r} has runtime_backend='external' but no endpoint")
        return RuntimeEndpoint(url=server.allowed_endpoint, transport=server.transport, handle="")

    runtime = get_tool_runtime(server.runtime_backend)
    if server.runtime_handle:
        current_status = await runtime.status(server.runtime_handle)
        if current_status == "running" and server.live_endpoint:
            return RuntimeEndpoint(url=server.live_endpoint, transport=server.transport, handle=server.runtime_handle)

    endpoint = await runtime.launch(_server_spec_from_row(server))
    server.runtime_handle = endpoint.handle
    server.live_endpoint = endpoint.url
    server.transport = endpoint.transport
    db.commit()
    return endpoint


async def discover_capabilities(db: Session, server: ToolServer) -> list[ToolCapability]:
    """(Re-)runs `tools/list` against `server` and replaces its cached
    ToolCapability rows with the fresh result.

    GUARD_TOOL_DEFINITION — each discovered tool's name/description is
    screened before it's ever trusted as an available capability. A
    malicious/compromised MCP server can otherwise poison a model's
    understanding of its own tools via the description text alone (a
    documented MCP "tool poisoning" attack class) with no chat ever having
    happened yet -- mirrors rag/ingest.py's "a blocked chunk never gets
    embedded" pattern: a blocked tool definition never becomes a usable
    ToolCapability, so the model never sees it as available at all."""
    endpoint = await ensure_launched(db, server)
    async with McpConnection(endpoint.url, endpoint.transport) as conn:
        discovered = await conn.list_tools()

    db.query(ToolCapability).filter_by(tool_server_id=server.id).delete()
    rows = []
    for t in discovered:
        guard = await guardrail_run(
            CheckPoint.TOOL_DEFINITION,
            f"Tool name: {t.name}\nDescription: {t.description}",
            {"tool_server_name": server.name},
            db,
        )
        if guard.action == "blocked":
            continue
        rows.append(
            ToolCapability(
                tool_server_id=server.id,
                tool_name=t.name,
                description=t.description,
                input_schema_json=t.input_schema,
            )
        )
    db.add_all(rows)
    db.commit()
    logger.info(
        "tool_discovery server=%s discovered=%d kept=%d excluded_by_guardrail=%d",
        server.name,
        len(discovered),
        len(rows),
        len(discovered) - len(rows),
    )
    return rows


def list_tool_specs(db: Session) -> list[ToolSpec]:
    rows = (
        db.query(ToolCapability)
        .join(ToolServer, ToolCapability.tool_server_id == ToolServer.id)
        .filter(ToolServer.enabled.is_(True))
        .all()
    )
    return [ToolSpec(name=r.tool_name, description=r.description, input_schema=r.input_schema_json) for r in rows]


async def call_tool_by_name(db: Session, call: ToolCall) -> tuple[str, bool]:
    capability: Optional[ToolCapability] = (
        db.query(ToolCapability)
        .join(ToolServer, ToolCapability.tool_server_id == ToolServer.id)
        .filter(ToolCapability.tool_name == call.name, ToolServer.enabled.is_(True))
        .first()
    )
    if capability is None:
        raise ToolNotFoundError(f"No enabled tool server provides a tool named {call.name!r}")

    server = db.get(ToolServer, capability.tool_server_id)
    endpoint = await ensure_launched(db, server)
    async with McpConnection(endpoint.url, endpoint.transport) as conn:
        outcome = await conn.call_tool(call.name, call.arguments)
    return outcome.text, outcome.is_error
