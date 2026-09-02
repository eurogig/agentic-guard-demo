"""Covers the public chat endpoint's error handling for LLM-provider
resolution failures -- both must surface as a friendly 503, never an
unhandled 500."""

from __future__ import annotations

import app.routers.public_chat as public_chat_module
from app.db.models.llm import LlmProviderConfig
from app.db.models.rag import RagSource


def test_chat_returns_503_when_no_active_provider(app_and_client):
    _, client, _ = app_and_client
    resp = client.post("/api/public/chat", json={"message": "hi", "session_id": None})
    assert resp.status_code == 503


def test_chat_returns_503_not_500_when_credential_is_undecryptable(app_and_client, admin_client):
    _, _, session_local = app_and_client
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "will-be-corrupted", "is_active": True},
    )

    # Simulate a MASTER_KEY rotation: overwrite the stored ciphertext with a
    # value that can never decrypt successfully, bypassing the normal
    # encrypt path entirely (this is the same class of corruption a real
    # key rotation produces).
    db = session_local()
    cfg = db.query(LlmProviderConfig).filter_by(is_active=True).one()
    from app.db.models.app_config import Credential

    cred = db.query(Credential).filter_by(scope=cfg.credential_scope, key_name="api_key").one()
    cred.secret_encrypted = "not-valid-base64-ciphertext-at-all"
    db.commit()
    db.close()

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None})
    assert resp.status_code == 503
    assert "decrypted" in resp.json()["detail"].lower()


class _FakeAgentResult:
    def __init__(self):
        self.session_id = "s1"
        self.response = "canned response"
        self.stopped_reason = "stop"
        self.session_reset = False
        self.guardrail_events = []
        self.tool_traces = []


def _setup_active_provider_and_rag_source(admin_client, session_local):
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "k", "is_active": True},
    )
    db = session_local()
    db.add(RagSource(name="notes.txt", source_type="uploaded", chunks_count=2))
    db.commit()
    db.close()


def _capture_rag_query_fn_and_min_similarity(monkeypatch):
    """Patches run_agent to capture its rag_query_fn, and query_context to
    capture what min_similarity it was called with -- avoids touching a
    real vector store or making a real embeddings call entirely."""
    captured = {}
    min_similarity_calls = []

    async def fake_run_agent(**kwargs):
        captured["rag_query_fn"] = kwargs["rag_query_fn"]
        return _FakeAgentResult()

    async def fake_query_context(provider, embedding_model, query_text, **kwargs):
        min_similarity_calls.append(kwargs.get("min_similarity"))
        return None

    monkeypatch.setattr(public_chat_module, "run_agent", fake_run_agent)
    monkeypatch.setattr(public_chat_module, "query_context", fake_query_context)
    return captured, min_similarity_calls


async def test_rag_query_fn_uses_no_threshold_when_gate_is_off_by_default(app_and_client, admin_client, monkeypatch):
    _, _, session_local = app_and_client
    _setup_active_provider_and_rag_source(admin_client, session_local)
    captured, min_similarity_calls = _capture_rag_query_fn_and_min_similarity(monkeypatch)

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None})
    assert resp.status_code == 200

    await captured["rag_query_fn"]("hi")
    assert min_similarity_calls == [None]


async def test_rag_query_fn_uses_configured_threshold_when_gate_is_enabled(app_and_client, admin_client, monkeypatch):
    _, _, session_local = app_and_client
    _setup_active_provider_and_rag_source(admin_client, session_local)
    admin_client.put(
        "/api/admin/config/security",
        json={"rag_relevance_gate_enabled": True, "rag_relevance_threshold": 60},
    )
    captured, min_similarity_calls = _capture_rag_query_fn_and_min_similarity(monkeypatch)

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None})
    assert resp.status_code == 200

    await captured["rag_query_fn"]("hi")
    assert min_similarity_calls == [0.6]
