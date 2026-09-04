"""Covers the model-whitelist/combobox routes: static per-vendor catalog
for direct providers, live-fetch-with-fallback for gateways, free text
(empty list) for Azure since deployment names are admin-defined."""

from __future__ import annotations

import httpx


def _install_ollama_tags_mock_transport(monkeypatch, handler):
    """Swaps the network transport used by _ollama_embedding_capable_models'
    httpx.AsyncClient for a MockTransport, so these tests are deterministic
    regardless of whether a real Ollama instance happens to be running on
    the machine executing them (unlike GatewayProvider.list_models, which
    tests here mock directly instead, /api/tags has no existing abstraction
    to substitute)."""
    real_async_client = httpx.AsyncClient

    def fake_async_client(*args, **kwargs):
        kwargs.pop("timeout", None)
        return real_async_client(transport=httpx.MockTransport(handler), timeout=5.0)

    monkeypatch.setattr("app.routers.admin_config.httpx.AsyncClient", fake_async_client)


def test_static_catalog_for_openai(admin_client):
    resp = admin_client.get("/api/admin/config/llm/models?kind=direct&provider=openai")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "static"
    assert "gpt-4o" in body["models"]


def test_azure_openai_returns_empty_freeform(admin_client):
    resp = admin_client.get("/api/admin/config/llm/models?kind=direct&provider=azure_openai")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "freeform"
    assert body["models"] == []


def test_unknown_direct_provider_returns_empty_list_not_an_error(admin_client):
    resp = admin_client.get("/api/admin/config/llm/models?kind=direct&provider=totally-made-up")
    assert resp.status_code == 200
    assert resp.json()["models"] == []


def test_gateway_kind_returns_fallback_list_for_the_create_form(admin_client):
    resp = admin_client.get("/api/admin/config/llm/models?kind=gateway&provider=litellm")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "fallback"
    assert len(body["models"]) > 0


def test_per_config_models_for_direct_provider_ignores_live_fetch(admin_client):
    created = admin_client.post(
        "/api/admin/config/llm", json={"kind": "direct", "provider": "anthropic", "model": "claude-sonnet-5"}
    ).json()
    resp = admin_client.get(f"/api/admin/config/llm/{created['id']}/models")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "static"
    assert "claude-sonnet-4-5-20250929" in body["models"]


def test_per_config_models_for_gateway_falls_back_when_fetch_fails(admin_client):
    # No real gateway is running at this base_url -- the live fetch must
    # fail closed to the fallback list, not error out.
    created = admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": "http://127.0.0.1:1", "model": "gpt-4o"},
    ).json()
    resp = admin_client.get(f"/api/admin/config/llm/{created['id']}/models")
    assert resp.status_code == 200
    assert resp.json()["source"] == "fallback"


def test_per_config_models_for_unknown_id_is_404(admin_client):
    resp = admin_client.get("/api/admin/config/llm/999999/models")
    assert resp.status_code == 404


def test_embedding_static_catalog_for_openai(admin_client):
    resp = admin_client.get("/api/admin/config/llm/embedding-models?kind=direct&provider=openai")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "static"
    assert "text-embedding-3-small" in body["models"]


def test_embedding_catalog_empty_for_anthropic():
    # Anthropic has no embeddings API at all -- confirmed no catalog entry,
    # matching how the frontend hides the embedding-model field entirely
    # for this provider rather than offering a choice that would fail.
    from app.llm.embedding_model_catalog import STATIC_EMBEDDING_MODEL_CATALOG

    assert "anthropic" not in STATIC_EMBEDDING_MODEL_CATALOG


def test_embedding_catalog_for_azure_openai(admin_client):
    resp = admin_client.get("/api/admin/config/llm/embedding-models?kind=direct&provider=azure_openai")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "static"
    assert "text-embedding-3-small" in body["models"]


def test_embedding_catalog_gateway_kind_returns_fallback(admin_client):
    resp = admin_client.get("/api/admin/config/llm/embedding-models?kind=gateway&provider=litellm")
    assert resp.status_code == 200
    assert resp.json()["source"] == "fallback"


def test_ollama_live_models_rejects_a_public_base_url(admin_client):
    # Unlike other gateways, this endpoint live-fetches BEFORE any row is
    # saved -- only safe because it's restricted to loopback/private-network
    # targets, same allow-list as external tool-server endpoints.
    resp = admin_client.get("/api/admin/config/llm/ollama-models?base_url=http://example.com/v1")
    assert resp.status_code == 400


def test_ollama_live_models_returns_502_when_nothing_is_listening(admin_client):
    resp = admin_client.get("/api/admin/config/llm/ollama-models?base_url=http://127.0.0.1:1/v1")
    assert resp.status_code == 502


def test_ollama_live_models_accepts_loopback_and_returns_live_source(admin_client, monkeypatch):
    from app.llm.gateway_provider import GatewayProvider

    async def fake_list_models(self):
        return ["llama3:latest", "deepseek-r1:latest"]

    monkeypatch.setattr(GatewayProvider, "list_models", fake_list_models)
    _install_ollama_tags_mock_transport(monkeypatch, lambda request: httpx.Response(200, json={"models": []}))

    resp = admin_client.get("/api/admin/config/llm/ollama-models?base_url=http://localhost:11434/v1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "live"
    assert body["models"] == ["llama3:latest", "deepseek-r1:latest"]


def test_ollama_live_models_detects_embedding_capable_models(admin_client, monkeypatch):
    from app.llm.gateway_provider import GatewayProvider

    async def fake_list_models(self):
        return ["llama3:latest", "nomic-embed-text:latest"]

    monkeypatch.setattr(GatewayProvider, "list_models", fake_list_models)

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/tags"
        return httpx.Response(
            200,
            json={
                "models": [
                    {"name": "llama3:latest", "capabilities": ["completion"]},
                    {"name": "nomic-embed-text:latest", "capabilities": ["embedding"]},
                ]
            },
        )

    _install_ollama_tags_mock_transport(monkeypatch, handler)

    resp = admin_client.get("/api/admin/config/llm/ollama-models?base_url=http://localhost:11434/v1")
    assert resp.status_code == 200
    assert resp.json()["embedding_models"] == ["nomic-embed-text:latest"]


def test_ollama_live_models_embedding_detection_fails_soft_when_tags_unreachable(admin_client, monkeypatch):
    """The embedding-capability check is best-effort -- if /api/tags can't
    be reached for any reason, the whole request must still succeed with
    the chat-model list intact, just an empty embedding_models."""
    from app.llm.gateway_provider import GatewayProvider

    async def fake_list_models(self):
        return ["llama3:latest"]

    monkeypatch.setattr(GatewayProvider, "list_models", fake_list_models)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("simulated: /api/tags unreachable", request=request)

    _install_ollama_tags_mock_transport(monkeypatch, handler)

    resp = admin_client.get("/api/admin/config/llm/ollama-models?base_url=http://localhost:11434/v1")
    assert resp.status_code == 200
    body = resp.json()
    assert body["models"] == ["llama3:latest"]
    assert body["embedding_models"] == []
