"""Every launched-server volume mount must resolve inside
TOOL_VOLUME_BASE_DIR — fixes the old app's unrestricted host directory
mounting (any admin-supplied path could be bind-mounted into a container).
Shared between the admin API (admin_tools.py) and the default-tool-server
seeder (db/seed.py) so both enforce the exact same containment rule."""

from __future__ import annotations

from pathlib import Path

from app.config import get_settings


class ToolVolumePathError(ValueError):
    pass


def resolve_tool_volume_host_path(host_path: str) -> str:
    base = Path(get_settings().tool_volume_base_dir).resolve()
    base.mkdir(parents=True, exist_ok=True)
    resolved = Path(host_path).resolve()
    if resolved != base and base not in resolved.parents:
        raise ToolVolumePathError(f"Volume host path {host_path!r} must be inside {base} (TOOL_VOLUME_BASE_DIR)")
    return str(resolved)
