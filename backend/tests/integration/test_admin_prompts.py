"""Covers the demo-prompt admin router's preferred-provider/model fields
and confirms the public response shape never exposes them."""

from __future__ import annotations


def _create_provider(admin_client, nickname="Claude"):
    return admin_client.post(
        "/api/admin/config/llm", json={"kind": "direct", "provider": "anthropic", "model": "claude-sonnet-5", "nickname": nickname}
    ).json()


def test_prompt_can_be_created_without_a_preference(admin_client):
    resp = admin_client.post("/api/admin/prompts", json={"title": "Plain", "content": "hello"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["preferred_llm_provider_id"] is None
    assert body["preferred_model"] is None


def test_prompt_can_be_created_with_a_preferred_provider_and_model(admin_client):
    provider = _create_provider(admin_client)
    resp = admin_client.post(
        "/api/admin/prompts",
        json={
            "title": "Claude-calibrated",
            "content": "hello",
            "preferred_llm_provider_id": provider["id"],
            "preferred_model": "claude-opus-4-1-20250805",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["preferred_llm_provider_id"] == provider["id"]
    assert body["preferred_model"] == "claude-opus-4-1-20250805"


def test_public_demo_prompts_never_expose_preferred_provider_fields(admin_client):
    provider = _create_provider(admin_client)
    admin_client.post(
        "/api/admin/prompts",
        json={"title": "Unique Title XYZ", "content": "hello", "preferred_llm_provider_id": provider["id"]},
    )

    resp = admin_client.get("/api/public/demo-prompts?q=Unique")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert "preferred_llm_provider_id" not in body[0]
    assert "preferred_model" not in body[0]


def test_prompt_can_be_edited_after_creation(admin_client):
    provider = _create_provider(admin_client)
    prompt = admin_client.post("/api/admin/prompts", json={"title": "Original", "content": "v1"}).json()

    resp = admin_client.put(
        f"/api/admin/prompts/{prompt['id']}",
        json={
            "title": "Edited",
            "content": "v2",
            "preferred_llm_provider_id": provider["id"],
            "preferred_model": "claude-opus-4-1-20250805",
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["title"] == "Edited"
    assert body["content"] == "v2"
    assert body["preferred_llm_provider_id"] == provider["id"]
    assert body["preferred_model"] == "claude-opus-4-1-20250805"

    listed = {p["id"]: p for p in admin_client.get("/api/admin/prompts").json()}
    assert listed[prompt["id"]]["title"] == "Edited"


def test_editing_a_prompt_without_resending_category_or_tags_clears_them(admin_client):
    """The update route is a full replace, not a partial patch -- documents
    that an editor UI must resend category/tags (carried over from the
    original row) or they revert to schema defaults. This is the exact
    risk the frontend edit form works around by preserving them."""
    created = admin_client.post(
        "/api/admin/prompts", json={"title": "Has category", "content": "hi", "category": "phishing", "tags": ["a", "b"]}
    ).json()
    assert created["category"] == "phishing"
    assert created["tags"] == ["a", "b"]

    resp = admin_client.put(f"/api/admin/prompts/{created['id']}", json={"title": "Has category", "content": "hi"})

    assert resp.status_code == 200
    body = resp.json()
    assert body["category"] == ""
    assert body["tags"] == []


def test_deleting_the_preferred_provider_sets_prompt_preference_to_null(admin_client):
    provider = _create_provider(admin_client)
    prompt = admin_client.post(
        "/api/admin/prompts",
        json={"title": "Orphan-prone", "content": "hello", "preferred_llm_provider_id": provider["id"]},
    ).json()

    del_resp = admin_client.delete(f"/api/admin/config/llm/{provider['id']}")
    assert del_resp.status_code == 200

    listed = {p["id"]: p for p in admin_client.get("/api/admin/prompts").json()}
    assert listed[prompt["id"]]["preferred_llm_provider_id"] is None
