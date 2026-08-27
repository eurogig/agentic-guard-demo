"""Regression guard for the old app's live secret-leak bug: `GET
/api/config` returned plaintext OpenAI/LiteLLM/Lakera API keys to any
visitor because a single model mixed public branding with credentials.
Here, plant a synthetic marker value in place of a credential and assert it
never appears verbatim in any response body, public or authenticated-admin.
(The marker below is not a real credential of any kind — it exists only so
this test can grep for it in response bodies.)"""

from __future__ import annotations

_PLANTED_MARKER = "planted-test-marker-must-never-leak-abc123"


def _seed_llm_config_with_marker(admin_client):
    resp = admin_client.post(
        "/api/admin/config/llm",
        json={
            "kind": "gateway",
            "provider": "litellm",
            "base_url": "http://localhost:4000",
            "model": "gpt-4o",
            "api_key": _PLANTED_MARKER,
            "is_active": True,
        },
    )
    assert resp.status_code == 200
    return resp


def test_public_branding_never_contains_marker(app_and_client, admin_client):
    _seed_llm_config_with_marker(admin_client)
    _, client, _ = app_and_client

    resp = client.get("/api/public/branding")
    assert resp.status_code == 200
    assert _PLANTED_MARKER not in resp.text


def test_admin_llm_list_never_contains_marker_value(admin_client):
    create_resp = _seed_llm_config_with_marker(admin_client)
    assert _PLANTED_MARKER not in create_resp.text
    assert create_resp.json()["has_api_key"] is True

    list_resp = admin_client.get("/api/admin/config/llm")
    assert list_resp.status_code == 200
    assert _PLANTED_MARKER not in list_resp.text
    assert all("api_key" not in row for row in list_resp.json()), "api_key field must never be present in the DTO"


def test_admin_security_endpoint_never_echoes_marker(admin_client):
    resp = admin_client.put(
        "/api/admin/config/security",
        json={"provider": "lakera", "lakera_api_key": _PLANTED_MARKER},
    )
    assert resp.status_code == 200

    get_resp = admin_client.get("/api/admin/config/security")
    assert get_resp.status_code == 200
    assert _PLANTED_MARKER not in get_resp.text
    assert get_resp.json()["has_lakera_key"] is True
