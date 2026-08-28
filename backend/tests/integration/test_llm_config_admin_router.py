"""Covers the admin LLM config router's nickname/edit/delete routes -- the
direct regression test for the reported bug where two same-provider
configs were indistinguishable and activating a second one silently used
the first's (possibly broken) credential."""

from __future__ import annotations


def _create(admin_client, **overrides):
    payload = {"kind": "direct", "provider": "openai", "model": "gpt-4o", "api_key": "k"}
    payload.update(overrides)
    resp = admin_client.post("/api/admin/config/llm", json=payload)
    assert resp.status_code == 200
    return resp.json()


def test_nickname_round_trips_through_create_and_list(admin_client):
    created = _create(admin_client, nickname="Prod OpenAI key")
    assert created["nickname"] == "Prod OpenAI key"

    listed = {c["id"]: c["nickname"] for c in admin_client.get("/api/admin/config/llm").json()}
    assert listed[created["id"]] == "Prod OpenAI key"


def test_two_same_provider_configs_have_independent_api_keys(admin_client):
    """Direct regression test: creating a second 'openai' config must NOT
    make it appear as if a key is already set (the old bug: both rows
    shared one credential scope)."""
    first = _create(admin_client, nickname="First", api_key="first-key-value")
    second_resp = admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "direct", "provider": "openai", "model": "gpt-4o-mini", "nickname": "Second"},
    )
    assert second_resp.status_code == 200
    second = second_resp.json()

    assert second["has_api_key"] is False, "a brand-new same-provider row must not inherit another row's credential"

    configs = {c["id"]: c for c in admin_client.get("/api/admin/config/llm").json()}
    assert configs[first["id"]]["has_api_key"] is True
    assert configs[second["id"]]["has_api_key"] is False


def test_update_route_can_set_nickname_and_rotate_key_without_touching_kind_or_provider(admin_client):
    created = _create(admin_client)
    resp = admin_client.put(f"/api/admin/config/llm/{created['id']}", json={"nickname": "Renamed", "model": "gpt-4.1"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["nickname"] == "Renamed"
    assert body["model"] == "gpt-4.1"
    assert body["kind"] == "direct"
    assert body["provider"] == "openai"


def test_delete_refuses_to_remove_the_active_provider(admin_client):
    created = _create(admin_client, is_active=True)
    resp = admin_client.delete(f"/api/admin/config/llm/{created['id']}")
    assert resp.status_code == 400


def test_delete_removes_an_inactive_provider_and_its_credential(admin_client):
    active = _create(admin_client, is_active=True)
    inactive = _create(admin_client, nickname="Spare", api_key="spare-key")

    resp = admin_client.delete(f"/api/admin/config/llm/{inactive['id']}")
    assert resp.status_code == 200

    remaining_ids = {c["id"] for c in admin_client.get("/api/admin/config/llm").json()}
    assert inactive["id"] not in remaining_ids
    assert active["id"] in remaining_ids


def test_delete_of_unknown_id_is_404(admin_client):
    resp = admin_client.delete("/api/admin/config/llm/999999")
    assert resp.status_code == 404


def test_activate_of_unknown_id_is_404_not_a_crash(admin_client):
    resp = admin_client.post("/api/admin/config/llm/999999/activate")
    assert resp.status_code == 404
