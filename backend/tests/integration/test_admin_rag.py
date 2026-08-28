"""Covers admin_rag.py's _require_llm error handling -- mirrors
test_public_chat.py's coverage for the same DecryptionError-vs-500 gap."""

from __future__ import annotations

from app.db.models.app_config import Credential
from app.db.models.llm import LlmProviderConfig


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
