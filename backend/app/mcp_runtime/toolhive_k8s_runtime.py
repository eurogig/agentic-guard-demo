"""ToolHive backend, Kubernetes Operator variant — creates/deletes
`MCPServer` custom resources (`toolhive.stacklok.dev/v1alpha1`) via the k8s
API instead of the CLI or ToolHive's own REST API. This is the
Kubernetes-native mode: the ToolHive Operator (a separate cluster
component — see the Helm chart) watches these resources and reconciles
them into an actual Deployment + Service per MCP server.

Grounded in real, documented facts (not guessed): the CRD's spec shape
(image/transport/proxyPort/mcpPort/resources) and the in-cluster access
pattern come from Stacklok's own operator tutorial
(https://docs.stacklok.com/toolhive/tutorials/toolhive-operator), which
documents the created Service name as `mcp-{name}-proxy` and a working
example status URL of the form
`http://mcp-{name}-proxy.{namespace}.svc.cluster.local:{proxyPort}/mcp`.
This implementation reads `status.url` directly from the resource rather
than reconstructing that Service name itself, so it doesn't need to keep
that convention in sync separately.

What's NOT confirmed: the exact field names/values used for "ready" in
`status` (the tutorial's `kubectl get mcpserver` output shows READY=True
and STATUS=Ready as display columns, not a raw JSON schema dump — this
implementation checks a couple of plausible field shapes defensively, but
that logic wants verification against a real MCPServer resource's `kubectl
get mcpserver <name> -o yaml` output before this ships in a live demo, the
same way the API-mode runtime still wants a live create/delete smoke test).
No live Kubernetes cluster was available during development to verify
either against.

Uses the official (synchronous) `kubernetes` client via `asyncio.to_thread`
rather than the less officially maintained `kubernetes_asyncio` package —
a lazily-imported optional dependency (`pip install .[k8s]`) since most
deployments (local Docker Compose) never touch this runtime at all.
"""

from __future__ import annotations

import asyncio
from typing import Any, Optional

from app.mcp_runtime.base import RuntimeEndpoint, ServerSpec, ToolRuntime

_GROUP = "toolhive.stacklok.dev"
_VERSION = "v1alpha1"
_PLURAL = "mcpservers"
_DEFAULT_TRANSPORT = "streamable-http"
_DEFAULT_PORT = 8080
_POLL_ATTEMPTS = 60
_POLL_DELAY_SECONDS = 1.0


class ToolHiveKubernetesError(RuntimeError):
    pass


def _build_custom_objects_api() -> Any:
    from kubernetes import client, config

    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()
    return client.CustomObjectsApi()


class ToolHiveKubernetesRuntime(ToolRuntime):
    def __init__(self, namespace: str = "toolhive-system", api: Optional[Any] = None):
        self._namespace = namespace
        # `api` is injectable for tests; production code always lazy-loads
        # the real client so importing this module doesn't require the
        # optional `kubernetes` package or a valid kubeconfig to exist.
        self._api = api

    def _get_api(self) -> Any:
        if self._api is None:
            self._api = _build_custom_objects_api()
        return self._api

    @property
    def isolation_level(self) -> str:
        return "ToolHive: sandboxed container, managed by the ToolHive Kubernetes Operator (MCPServer CRD)"

    async def launch(self, spec: ServerSpec) -> RuntimeEndpoint:
        api = self._get_api()
        body: dict[str, Any] = {
            "apiVersion": f"{_GROUP}/{_VERSION}",
            "kind": "MCPServer",
            "metadata": {"name": spec.name, "namespace": self._namespace},
            "spec": {
                "image": spec.image,
                "transport": _DEFAULT_TRANSPORT,
                "proxyPort": _DEFAULT_PORT,
                "mcpPort": _DEFAULT_PORT,
            },
        }
        try:
            await asyncio.to_thread(
                api.create_namespaced_custom_object, _GROUP, _VERSION, self._namespace, _PLURAL, body
            )
        except Exception as exc:
            raise ToolHiveKubernetesError(f"Failed to create MCPServer {spec.name!r}: {exc}") from exc

        return await self._wait_for_endpoint(api, spec.name)

    async def _wait_for_endpoint(self, api: Any, name: str) -> RuntimeEndpoint:
        last_status = "unknown"
        for _ in range(_POLL_ATTEMPTS):
            try:
                obj = await asyncio.to_thread(
                    api.get_namespaced_custom_object, _GROUP, _VERSION, self._namespace, _PLURAL, name
                )
            except Exception as exc:  # noqa: BLE001 — transient during creation, retried
                last_status = str(exc)
                await asyncio.sleep(_POLL_DELAY_SECONDS)
                continue
            status = obj.get("status") or {}
            url = status.get("url")
            if url:
                return RuntimeEndpoint(url=url, transport="streamable_http", handle=name)
            last_status = status.get("phase", "unknown")
            await asyncio.sleep(_POLL_DELAY_SECONDS)
        raise ToolHiveKubernetesError(f"MCPServer {name!r} never reported a status.url (last: {last_status})")

    async def teardown(self, handle: str) -> None:
        api = self._get_api()
        try:
            await asyncio.to_thread(
                api.delete_namespaced_custom_object, _GROUP, _VERSION, self._namespace, _PLURAL, handle
            )
        except Exception as exc:
            if "404" not in str(exc) and "NotFound" not in str(exc):
                raise ToolHiveKubernetesError(f"Failed to delete MCPServer {handle!r}: {exc}") from exc

    async def status(self, handle: str) -> str:
        api = self._get_api()
        try:
            obj = await asyncio.to_thread(
                api.get_namespaced_custom_object, _GROUP, _VERSION, self._namespace, _PLURAL, handle
            )
        except Exception:  # noqa: BLE001 — any lookup failure just means "unknown" to callers
            return "unknown"
        status = obj.get("status") or {}
        if status.get("ready") is True or status.get("phase") == "Ready":
            return "running"
        if status.get("phase") in ("Failed", "Terminating"):
            return "stopped"
        return "unknown"
