"""Covers the public chat endpoint's error handling for LLM-provider
resolution failures -- both must surface as a friendly 503, never an
unhandled 500."""

from __future__ import annotations

from app.db.models.llm import LlmProviderConfig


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
