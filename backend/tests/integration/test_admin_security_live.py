"""The presenter-facing live-demo override (`/admin/config/security/live`)
is deliberately separate from `/admin/config/security` -- process-memory
only, never persisted, see guardrails/service.py's module docstring.
Global process state, so every test restores the None ("no override")
default afterward."""

from __future__ import annotations

import pytest

from app.guardrails.service import set_demo_guardrail_mode


@pytest.fixture(autouse=True)
def _restore_demo_guardrail_mode():
    yield
    set_demo_guardrail_mode(None)


def test_defaults_to_no_override(admin_client):
    resp = admin_client.get("/api/admin/config/security/live")
    assert resp.status_code == 200
    assert resp.json() == {"mode": None}


@pytest.mark.parametrize("mode", ["monitor", "off", "enforce"])
def test_round_trips_through_put(admin_client, mode):
    resp = admin_client.put("/api/admin/config/security/live", json={"mode": mode})
    assert resp.status_code == 200
    assert resp.json() == {"mode": mode}

    resp = admin_client.get("/api/admin/config/security/live")
    assert resp.json() == {"mode": mode}


def test_put_null_clears_the_override(admin_client):
    admin_client.put("/api/admin/config/security/live", json={"mode": "off"})
    resp = admin_client.put("/api/admin/config/security/live", json={"mode": None})
    assert resp.status_code == 200
    assert resp.json() == {"mode": None}


def test_rejects_unknown_mode(admin_client):
    resp = admin_client.put("/api/admin/config/security/live", json={"mode": "bogus"})
    assert resp.status_code == 400


def test_requires_admin_auth(app_and_client):
    _, client, _ = app_and_client
    assert client.get("/api/admin/config/security/live").status_code == 401
    assert client.put("/api/admin/config/security/live", json={"mode": "off"}).status_code == 401
