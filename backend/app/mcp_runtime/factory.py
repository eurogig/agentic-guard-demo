from __future__ import annotations

from functools import lru_cache

from app.config import get_settings
from app.mcp_runtime.base import ToolRuntime


@lru_cache
def get_tool_runtime(backend: str) -> ToolRuntime:
    """Cached per backend name — the ToolHive runtimes are stateless
    enough to share, and DockerRuntime holds a single docker.from_env()
    client that's fine to reuse across calls.

    `backend` is the admin-facing `ToolServer.runtime_backend` value
    ("toolhive" | "docker" | "external", the last handled elsewhere) — it
    does NOT distinguish ToolHive's CLI vs. API integration mode, which is
    an environment/infra concern (settings.toolhive_mode), not something
    an SE should need to think about per tool server.
    """
    if backend == "toolhive":
        settings = get_settings()
        if settings.toolhive_mode == "k8s":
            from app.mcp_runtime.toolhive_k8s_runtime import ToolHiveKubernetesRuntime

            return ToolHiveKubernetesRuntime(namespace=settings.toolhive_k8s_namespace)
        if settings.toolhive_mode == "api":
            from app.mcp_runtime.toolhive_api_runtime import ToolHiveApiRuntime

            return ToolHiveApiRuntime(
                base_url=settings.toolhive_api_url,
                endpoint_host_override=settings.toolhive_endpoint_host_override,
            )
        from app.mcp_runtime.toolhive_cli_runtime import ToolHiveCliRuntime

        return ToolHiveCliRuntime()
    if backend == "docker":
        from app.mcp_runtime.docker_runtime import DockerRuntime

        return DockerRuntime()
    raise ValueError(f"Unknown tool runtime backend: {backend!r} (expected 'toolhive' or 'docker')")
