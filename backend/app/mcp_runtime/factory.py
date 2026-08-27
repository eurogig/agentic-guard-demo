from __future__ import annotations

from functools import lru_cache

from app.mcp_runtime.base import ToolRuntime


@lru_cache
def get_tool_runtime(backend: str) -> ToolRuntime:
    """Cached per backend name — ToolHiveRuntime is stateless enough to
    share, and DockerRuntime holds a single docker.from_env() client that's
    fine to reuse across calls."""
    if backend == "toolhive":
        from app.mcp_runtime.toolhive_runtime import ToolHiveRuntime

        return ToolHiveRuntime()
    if backend == "docker":
        from app.mcp_runtime.docker_runtime import DockerRuntime

        return DockerRuntime()
    raise ValueError(f"Unknown tool runtime backend: {backend!r} (expected 'toolhive' or 'docker')")
