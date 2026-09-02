"""system_prompt does not live on the Branding endpoints -- it moved to its
own Agent Behavior tab/endpoint (see test_admin_agent_behavior.py) since
Branding is otherwise pure landing-page marketing content, and its
response schema is deliberately shared with the *public*, unauthenticated
branding endpoint. This locks in the removal so it can't silently regress
back onto a schema that must never carry it."""

from __future__ import annotations


def test_branding_put_ignores_system_prompt(admin_client):
    resp = admin_client.put("/api/admin/config/branding", json={"system_prompt": "You are a pirate."})
    assert resp.status_code == 200
    assert "system_prompt" not in resp.json()


def test_branding_get_never_returns_system_prompt(admin_client):
    data = admin_client.get("/api/admin/config/branding").json()
    assert "system_prompt" not in data
