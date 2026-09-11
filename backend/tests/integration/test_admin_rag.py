"""Covers admin_rag.py's _require_llm error handling -- mirrors
test_public_chat.py's coverage for the same DecryptionError-vs-500 gap."""

from __future__ import annotations

import app.routers.admin_rag as admin_rag_module
from app.db.models.app_config import Credential
from app.db.models.llm import LlmProviderConfig
from app.db.models.rag import RagSource
from app.llm.openai_provider import OpenAIProvider


def test_generate_seed_pack_returns_503_when_no_active_provider(admin_client):
    resp = admin_client.post("/api/admin/rag/generate-seed-pack", json={"topic": "widgets"})
    assert resp.status_code == 503


def test_generate_seed_pack_returns_503_not_500_when_credential_is_undecryptable(app_and_client, admin_client):
    _, _, session_local = app_and_client
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "will-be-corrupted", "is_active": True},
    )

    db = session_local()
    cfg = db.query(LlmProviderConfig).filter_by(is_active=True).one()
    cred = db.query(Credential).filter_by(scope=cfg.credential_scope, key_name="api_key").one()
    cred.secret_encrypted = "not-valid-base64-ciphertext-at-all"
    db.commit()
    db.close()

    resp = admin_client.post("/api/admin/rag/generate-seed-pack", json={"topic": "widgets"})
    assert resp.status_code == 503
    assert "decrypted" in resp.json()["detail"].lower()


def test_upload_rejects_unsupported_extension(admin_client):
    resp = admin_client.post(
        "/api/admin/rag/upload", files={"file": ("malware.exe", b"whatever", "application/octet-stream")}
    )
    assert resp.status_code == 400
    assert ".exe" in resp.json()["detail"]


def test_upload_rejects_csv(admin_client):
    """CSV is deliberately unsupported here -- structured/PII-shaped uploads
    go through the Database tab as a real SQL table instead, never
    unconditionally injected into every turn's context like RAG. See
    RAG_DESIGN.md and app/database_tool/."""
    resp = admin_client.post(
        "/api/admin/rag/upload", files={"file": ("customers.csv", b"name\nfoo\n", "text/csv")}
    )
    assert resp.status_code == 400
    assert ".csv" in resp.json()["detail"]


def test_upload_rejects_empty_file(admin_client):
    admin_client.post(
        "/api/admin/config/llm", json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "k", "is_active": True}
    )
    resp = admin_client.post("/api/admin/rag/upload", files={"file": ("empty.txt", b"", "text/plain")})
    assert resp.status_code == 400
    assert "empty" in resp.json()["detail"].lower()


def test_upload_rejects_unsupported_extension_even_without_an_active_provider(app_and_client, admin_client):
    """Type validation happens before _require_llm -- a bad file type
    should fail fast regardless of LLM config state."""
    resp = admin_client.post(
        "/api/admin/rag/upload", files={"file": ("data.json", b"{}", "application/json")}
    )
    assert resp.status_code == 400


def test_generate_seed_pack_returns_a_preview_without_storing_anything(app_and_client, admin_client, monkeypatch):
    """generate-seed-pack must be LLM-only -- nothing gets embedded/stored
    until the admin approves the draft via /store-seed-pack."""
    _, _, session_local = app_and_client
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "k", "is_active": True},
    )

    async def fake_generate_seed_pack(provider, model, topic, business_name, industry, doc_type):
        return f"Draft about {topic!r} for {business_name} ({industry}, {doc_type})"

    monkeypatch.setattr(admin_rag_module, "generate_seed_pack", fake_generate_seed_pack)

    resp = admin_client.post(
        "/api/admin/rag/generate-seed-pack", json={"topic": "refund policy", "industry": "Retail"}
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["topic"] == "refund policy"
    assert body["industry"] == "Retail"
    assert "refund policy" in body["content"]

    db = session_local()
    assert db.query(RagSource).count() == 0
    db.close()


def test_store_seed_pack_creates_a_rag_source_from_the_approved_content(app_and_client, admin_client, monkeypatch, tmp_path):
    from app import config as config_module

    # ingest_bytes's default vector store is get_vector_store(), which reads
    # settings.data_dir -- must redirect it to a tmp dir, or this would hit
    # the real dev-data Chroma collection (whose existing embeddings are a
    # different, real dimension) via the app's own default data directory.
    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))

    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "k", "is_active": True},
    )

    async def fake_embed(self, texts, model):
        return [[0.0] for _ in texts]

    monkeypatch.setattr(OpenAIProvider, "embed", fake_embed)

    resp = admin_client.post(
        "/api/admin/rag/store-seed-pack",
        json={"topic": "refund policy", "content": "Refunds are accepted within thirty days."},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "refund policy"
    assert body["source_type"] == "generated"
    assert body["chunks_count"] >= 1


def test_store_seed_pack_returns_503_when_no_active_provider(admin_client):
    resp = admin_client.post(
        "/api/admin/rag/store-seed-pack", json={"topic": "refund policy", "content": "some content"}
    )
    assert resp.status_code == 503
