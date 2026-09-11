"""fix seeded tool server launch specs (transport, target port, fs args)

Revision ID: b7c31d9e42a0
Revises: d28c9ed45dfb
Create Date: 2026-09-11 11:58:00.000000

"""
import json
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b7c31d9e42a0'
down_revision: Union[str, None] = 'd28c9ed45dfb'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Keyed by the image prefix the fix applies to, so a row an admin has since
# repointed at a different image is left alone. seed_default_tool_servers()
# deliberately never touches rows that already exist (an admin's edits must
# survive a re-run), so an existing demo DB can't pick any of this up on its
# own -- it has to happen here.
_FIXES = {
    # gofetch and sqlite-mcp both serve streamable-http themselves rather than
    # speaking stdio. Bridged as stdio, ToolHive reports the workload "running"
    # while every MCP request times out, so the Tools tab shows the server with
    # no capabilities and -- because the failure is a timeout, not an error --
    # no error either.
    "ghcr.io/stackloklabs/gofetch/server": {"transport": "streamable-http", "container_port": 8080},
    "ghcr.io/stackloklabs/sqlite-mcp/server": {"transport": "streamable-http", "container_port": 8080},
    # mcp-server-filesystem takes its allowed directories as argv and exits with
    # a usage message if given none -- mounting the volume is not enough. With
    # no args the container crash-loops behind a proxy that still reports
    # "running".
    "mcp/filesystem": {"args": ["/data"], "transport": "stdio"},
}

_PREVIOUS = {
    "ghcr.io/stackloklabs/gofetch/server": {"transport": None, "container_port": 8000},
    "ghcr.io/stackloklabs/sqlite-mcp/server": {"transport": None, "container_port": 8080},
    "mcp/filesystem": {"args": [], "transport": None},
}


def _apply(fixes: dict) -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, launch_spec_json FROM tool_servers")).fetchall()
    for row_id, raw in rows:
        spec = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
        image = str(spec.get("image", ""))
        patch = next((v for prefix, v in fixes.items() if image.startswith(prefix)), None)
        if patch is None:
            continue
        for key, value in patch.items():
            if value is None:
                spec.pop(key, None)
            else:
                spec[key] = value
        conn.execute(
            sa.text(
                "UPDATE tool_servers SET launch_spec_json = :spec, runtime_handle = NULL, "
                "live_endpoint = NULL WHERE id = :id"
            ),
            {"spec": json.dumps(spec), "id": row_id},
        )
        # runtime_handle/live_endpoint are cleared so the next use relaunches
        # rather than adopting a workload built from the broken spec. Nothing is
        # lost by doing so: ToolHive assigns a fresh random proxy port on every
        # recreate, so a recorded URL is only ever a cache.


def upgrade() -> None:
    _apply(_FIXES)


def downgrade() -> None:
    _apply(_PREVIOUS)
