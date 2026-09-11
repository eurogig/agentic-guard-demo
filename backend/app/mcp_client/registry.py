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
        # How the *image* speaks MCP (almost always stdio), which is a
        # different thing from ToolServer.transport -- that one records how
        # *we* reach the proxy ToolHive puts in front of it.
        transport=spec.get("transport", "stdio"),
        container_port=spec.get("container_port", 8000),
        read_only_rootfs=spec.get("read_only_rootfs", False),
    )


def _record_endpoint(db: Session, server: ToolServer, endpoint: RuntimeEndpoint) -> None:
    """Persists `endpoint` onto `server`, committing only when something
    actually moved (this runs on every tool call)."""
    if (server.runtime_handle, server.live_endpoint, server.transport) == (
        endpoint.handle,
        endpoint.url,
        endpoint.transport,
    ):
        return
    if server.live_endpoint and server.live_endpoint != endpoint.url:
        logger.info(
            "tool_endpoint_moved server=%s from=%s to=%s",
            server.name,
            server.live_endpoint,
            endpoint.url,
        )
    server.runtime_handle = endpoint.handle
    server.live_endpoint = endpoint.url
    server.transport = endpoint.transport
    db.commit()


async def ensure_launched(db: Session, server: ToolServer) -> RuntimeEndpoint:
    """Returns a live endpoint for `server`, launching it via the configured
    runtime backend if it isn't already running.

    The recorded `live_endpoint` is a cache, never the answer: it is only
    trusted for backends that can't tell us where a workload is right now
    (`resolve_endpoint` returning None). ToolHive can, and must be asked --
    it assigns a *fresh random proxy port* every time a workload is created,
    so the URL we stored at launch time goes stale on any restart or recreate
    while `status()` still cheerfully reports "running". Trusting the stored
    URL there sends every tool call to a port nothing is listening on, which
    surfaces as a connection that hangs until it's cancelled rather than as
    anything that names the real problem."""
    if server.runtime_backend == "external":
        if not server.allowed_endpoint:
            raise ToolNotFoundError(f"Tool server {server.name!r} has runtime_backend='external' but no endpoint")
        return RuntimeEndpoint(url=server.allowed_endpoint, transport=server.transport, handle="")

    runtime = get_tool_runtime(server.runtime_backend)
    if server.runtime_handle:
        current = await runtime.resolve_endpoint(server.runtime_handle)
        if current is not None:
            _record_endpoint(db, server, current)
            return current
        if server.live_endpoint and await runtime.status(server.runtime_handle) == "running":
            return RuntimeEndpoint(url=server.live_endpoint, transport=server.transport, handle=server.runtime_handle)

    endpoint = await runtime.launch(_server_spec_from_row(server))
    _record_endpoint(db, server, endpoint)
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
