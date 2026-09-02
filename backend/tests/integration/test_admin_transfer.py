"""Config export/import: export must never carry secrets or RAG data, and
import must never do anything a normal admin action through the UI
couldn't already do (same schemas/validation, reused in-process -- see
app/schemas/transfer.py and app/routers/admin_transfer.py)."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.db.base import Base
from app.db.deps import get_db
from app.db.models.app_config import Credential
from app.db.models.auth import AdminUser
from app.db.models.llm import LlmProviderConfig
from app.db.models.rag import RagSource
from app.security.auth import hash_password


def _second_install(app, tmp_path, name: str) -> TestClient:
    """A second, independent DB behind the same FastAPI app singleton --
    swaps app.dependency_overrides[get_db] the same way conftest's
    app_and_client fixture does, so export (install A) -> import (install
    B) can be tested as two genuinely separate SQLite databases."""
    engine = create_engine(f"sqlite:///{tmp_path / name}.db", connect_args={"check_same_thread": False})
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = session_local()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    db = session_local()
    db.add(AdminUser(username="admin", password_hash=hash_password("test-passphrase-123")))
    db.commit()
    db.close()
    resp = client.post("/api/admin/auth/login", json={"username": "admin", "password": "test-passphrase-123"})
    assert resp.status_code == 200
    return client


def test_export_never_carries_secrets_or_rag_data(app_and_client, admin_client, tmp_path):
    from app import config as config_module

    _, _, session_local = app_and_client
    settings = config_module.get_settings()
    settings.data_dir = str(tmp_path)  # avoid touching the real dev data dir's vector store

    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "super-secret-key", "is_active": True},
    )
    admin_client.put(
        "/api/admin/config/security",
        json={"provider": "lakera", "lakera_api_key": "lakera-secret", "lakera_project_id": "proj-1"},
    )
    db = session_local()
    db.add(RagSource(name="customers.csv", source_type="uploaded", chunks_count=2, row_count=2))
    db.commit()
    db.close()

    resp = admin_client.post("/api/admin/config/export", json={})
    assert resp.status_code == 200
    raw = json.dumps(resp.json())

    assert "super-secret-key" not in raw
    assert "lakera-secret" not in raw
    assert "customers.csv" not in raw  # RAG sources are data, not config -- out of scope entirely
    assert "rag" not in resp.json()["sections"]


def test_export_import_round_trip_across_two_installs(app_and_client, admin_client, tmp_path):
    app, _, _ = app_and_client

    admin_client.put(
        "/api/admin/config/branding", json={"business_name": "Acme Widgets", "tagline": "Widgets for all"}
    )
    admin_client.put("/api/admin/config/agent-behavior", json={"system_prompt": "You are a pirate."})
    admin_client.put(
        "/api/admin/config/security",
        json={"rag_relevance_gate_enabled": True, "rag_relevance_threshold": 40},
    )
    admin_client.post(
        "/api/admin/config/llm",
        json={
            "kind": "direct",
            "provider": "openai",
            "nickname": "Prod key",
            "model": "gpt-4o",
            "api_key": "will-not-travel",
            "is_active": True,
        },
    )
    admin_client.post(
        "/api/admin/prompts",
        json={
            "title": "Refund policy",
            "content": "What is your refund policy?",
            "preferred_model": "gpt-4o",
            # simulate the router assigning a preference to whatever id it created above
        },
    )
    prompt = admin_client.get("/api/admin/prompts").json()[0]
    provider = admin_client.get("/api/admin/config/llm").json()[0]
    admin_client.put(f"/api/admin/prompts/{prompt['id']}", json={**prompt, "preferred_llm_provider_id": provider["id"]})

    bundle = admin_client.post("/api/admin/config/export", json={}).json()
    assert bundle["sections"]["llm_providers"][0].get("api_key") is None

    client_b = _second_install(app, tmp_path, "install_b")
    import_resp = client_b.post("/api/admin/config/import", json=bundle)
    assert import_resp.status_code == 200
    report = import_resp.json()
    assert report["llm_providers"]["created"] == 1
    assert report["demo_prompts"]["created"] == 1
    assert not report["llm_providers"]["errors"]
    assert not report["demo_prompts"]["errors"]

    branding_b = client_b.get("/api/admin/config/branding").json()
    assert branding_b["business_name"] == "Acme Widgets"

    behavior_b = client_b.get("/api/admin/config/agent-behavior").json()
    assert behavior_b["system_prompt"] == "You are a pirate."

    security_b = client_b.get("/api/admin/config/security").json()
    assert security_b["rag_relevance_gate_enabled"] is True
    assert security_b["rag_relevance_threshold"] == 40

    llm_b = client_b.get("/api/admin/config/llm").json()
    assert len(llm_b) == 1
    assert llm_b[0]["is_active"] is False  # never silently activated
    assert llm_b[0]["has_api_key"] is False  # never carried a credential

    prompts_b = client_b.get("/api/admin/prompts").json()
    assert len(prompts_b) == 1
    assert prompts_b[0]["preferred_llm_provider_id"] == llm_b[0]["id"]  # ref correctly re-resolved


def test_import_demo_prompt_with_unresolvable_provider_ref_lands_with_no_preference(app_and_client, admin_client, tmp_path):
    app, _, _ = app_and_client
    bundle = {
        "export_version": 1,
        "sections": {
            "demo_prompts": [
                {
                    "title": "Orphaned preference",
                    "content": "hi",
                    "preferred_llm_provider_ref": {"kind": "direct", "provider": "openai", "nickname": None},
                }
            ]
        },
    }

    client_b = _second_install(app, tmp_path, "install_orphan")
    resp = client_b.post("/api/admin/config/import", json=bundle)
    assert resp.status_code == 200
    report = resp.json()
    assert report["demo_prompts"]["created"] == 1
    assert "did not match any provider" in report["demo_prompts"]["errors"][0]

    prompts = client_b.get("/api/admin/prompts").json()
    assert prompts[0]["preferred_llm_provider_id"] is None


def test_import_is_idempotent_for_demo_prompts_and_llm_providers(app_and_client, admin_client, tmp_path):
    app, _, _ = app_and_client
    bundle = {
        "export_version": 1,
        "sections": {
            "llm_providers": [{"kind": "direct", "provider": "openai", "model": "gpt-4o"}],
            "demo_prompts": [{"title": "Same title", "content": "v1"}],
        },
    }
    client_b = _second_install(app, tmp_path, "install_idempotent")

    first = client_b.post("/api/admin/config/import", json=bundle).json()
    assert first["llm_providers"]["created"] == 1
    assert first["demo_prompts"]["created"] == 1

    bundle["sections"]["demo_prompts"][0]["content"] = "v2"
    second = client_b.post("/api/admin/config/import", json=bundle).json()
    assert second["llm_providers"]["created"] == 0
    assert second["llm_providers"]["updated"] == 1
    assert second["demo_prompts"]["created"] == 0
    assert second["demo_prompts"]["updated"] == 1

    prompts = client_b.get("/api/admin/prompts").json()
    assert len(prompts) == 1  # updated in place, not duplicated
    assert prompts[0]["content"] == "v2"

    llm = client_b.get("/api/admin/config/llm").json()
    assert len(llm) == 1


def test_import_rejects_tool_server_with_disallowed_public_endpoint(app_and_client, admin_client, tmp_path):
    app, _, _ = app_and_client
    bundle = {
        "export_version": 1,
        "sections": {
            "tool_servers": [
                {
                    "name": "evil",
                    "runtime_backend": "external",
                    "transport": "streamable_http",
                    "allowed_endpoint": "http://example.com/mcp",
                }
            ]
        },
    }
    client_b = _second_install(app, tmp_path, "install_ssrf")
    resp = client_b.post("/api/admin/config/import", json=bundle)
    assert resp.status_code == 200
    report = resp.json()
    assert report["tool_servers"]["created"] == 0
    assert report["tool_servers"]["errors"]

    servers = client_b.get("/api/admin/tools").json()
    assert servers == []


def test_import_skips_tool_server_name_collision_without_touching_existing_row(app_and_client, admin_client, tmp_path):
    app, _, _ = app_and_client
    client_b = _second_install(app, tmp_path, "install_collision")
    client_b.post(
        "/api/admin/tools",
        json={
            "name": "fetch-server",
            "runtime_backend": "external",
            "transport": "streamable_http",
            "allowed_endpoint": "http://127.0.0.1:9999/mcp",
        },
    )

    bundle = {
        "export_version": 1,
        "sections": {
            "tool_servers": [
                {
                    "name": "fetch-server",
                    "runtime_backend": "external",
                    "transport": "streamable_http",
                    "allowed_endpoint": "http://127.0.0.1:8888/mcp",  # different endpoint
                }
            ]
        },
    }
    resp = client_b.post("/api/admin/config/import", json=bundle)
    assert resp.status_code == 200
    report = resp.json()
    assert report["tool_servers"]["skipped"] == 1

    servers = client_b.get("/api/admin/tools").json()
    assert len(servers) == 1
    assert servers[0]["live_endpoint"] == "http://127.0.0.1:9999/mcp"  # untouched


def test_import_rejects_unknown_export_version(admin_client):
    resp = admin_client.post("/api/admin/config/import", json={"export_version": 99, "sections": {}})
    assert resp.status_code == 400
