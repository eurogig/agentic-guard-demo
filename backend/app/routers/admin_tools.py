from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.deps import get_db
from app.db.models.tools import ToolCapability, ToolServer
from app.mcp_client.registry import discover_capabilities
from app.mcp_runtime.factory import get_tool_runtime
from app.schemas.tools import ToolCapabilityOut, ToolServerCreate, ToolServerOut
from app.security.auth import get_current_admin
from app.security.url_allowlist import UrlNotAllowedError, validate_tool_endpoint

router = APIRouter(prefix="/api/admin/tools", tags=["admin-tools"], dependencies=[Depends(get_current_admin)])

_VALID_BACKENDS = {"toolhive", "docker", "external"}
_VALID_TRANSPORTS = {"sse", "streamable_http"}


def _validate_volume_host_path(host_path: str) -> str:
    """Every launched-server volume mount must resolve inside
    TOOL_VOLUME_BASE_DIR — fixes the old app's unrestricted host directory
    mounting (any admin-supplied path could be bind-mounted into a
    container)."""
    base = Path(get_settings().tool_volume_base_dir).resolve()
    base.mkdir(parents=True, exist_ok=True)
    resolved = Path(host_path).resolve()
    if resolved != base and base not in resolved.parents:
        raise HTTPException(
            status_code=400,
            detail=f"Volume host path {host_path!r} must be inside {base} (TOOL_VOLUME_BASE_DIR)",
        )
    return str(resolved)


def _to_out(db: Session, server: ToolServer) -> ToolServerOut:
    caps = db.query(ToolCapability).filter_by(tool_server_id=server.id).all()
    if server.runtime_backend == "external":
        isolation_level = "External: pre-existing endpoint, not launched/sandboxed by this app"
    else:
        isolation_level = get_tool_runtime(server.runtime_backend).isolation_level
    return ToolServerOut(
        id=server.id,
        name=server.name,
        transport=server.transport,
        runtime_backend=server.runtime_backend,
        enabled=server.enabled,
        isolation_level=isolation_level,
        live_endpoint=server.live_endpoint,
        capabilities=[
            ToolCapabilityOut(tool_name=c.tool_name, description=c.description, input_schema_json=c.input_schema_json)
            for c in caps
        ],
    )


@router.get("", response_model=list[ToolServerOut])
def list_tool_servers(db: Session = Depends(get_db)):
    return [_to_out(db, s) for s in db.query(ToolServer).all()]


@router.post("", response_model=ToolServerOut)
def create_tool_server(payload: ToolServerCreate, db: Session = Depends(get_db)):
    if payload.runtime_backend not in _VALID_BACKENDS:
        raise HTTPException(status_code=400, detail=f"runtime_backend must be one of {sorted(_VALID_BACKENDS)}")
    if payload.transport not in _VALID_TRANSPORTS:
        raise HTTPException(status_code=400, detail=f"transport must be one of {sorted(_VALID_TRANSPORTS)}")

    if payload.runtime_backend == "external":
        if not payload.allowed_endpoint:
            raise HTTPException(status_code=400, detail="allowed_endpoint is required for runtime_backend='external'")
        try:
            validate_tool_endpoint(payload.allowed_endpoint)
        except UrlNotAllowedError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        launch_spec_json = {}
        live_endpoint = payload.allowed_endpoint
    else:
        if not payload.image:
            raise HTTPException(status_code=400, detail="image is required for toolhive/docker runtime_backend")
        validated_volumes = [(_validate_volume_host_path(host), container) for host, container in payload.volumes]
        launch_spec_json = {
            "image": payload.image,
            "args": payload.args,
            "volumes": [list(v) for v in validated_volumes],
            "network_isolation": payload.network_isolation,
            "permission_profile": payload.permission_profile,
            "container_port": payload.container_port,
            "read_only_rootfs": payload.read_only_rootfs,
        }
        live_endpoint = None

    server = ToolServer(
        name=payload.name,
        transport=payload.transport,
        runtime_backend=payload.runtime_backend,
        launch_spec_json=launch_spec_json,
        allowed_endpoint=payload.allowed_endpoint if payload.runtime_backend == "external" else None,
        enabled=payload.enabled,
        live_endpoint=live_endpoint,
    )
    db.add(server)
    db.commit()
    return _to_out(db, server)


@router.post("/{server_id}/refresh", response_model=ToolServerOut)
async def refresh_capabilities(server_id: int, db: Session = Depends(get_db)):
    server = db.get(ToolServer, server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Not found")
    await discover_capabilities(db, server)
    return _to_out(db, server)


@router.put("/{server_id}/enabled")
def set_enabled(server_id: int, enabled: bool, db: Session = Depends(get_db)):
    server = db.get(ToolServer, server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Not found")
    server.enabled = enabled
    db.commit()
    return {"ok": True}


@router.delete("/{server_id}")
async def delete_tool_server(server_id: int, db: Session = Depends(get_db)):
    server = db.get(ToolServer, server_id)
    if server is None:
        raise HTTPException(status_code=404, detail="Not found")
    if server.runtime_backend != "external" and server.runtime_handle:
        runtime = get_tool_runtime(server.runtime_backend)
        await runtime.teardown(server.runtime_handle)
    db.query(ToolCapability).filter_by(tool_server_id=server.id).delete()
    db.delete(server)
    db.commit()
    return {"ok": True}
