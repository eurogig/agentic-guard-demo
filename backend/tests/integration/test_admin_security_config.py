"""Regression test for a real bug: on a fresh install with no
`guardrail_config` row yet, `GET /admin/config/security` returned
`provider`/`enabled_checkpoints`/`mode_per_checkpoint` as null, because the
handler checked `cfg.id is None` on a freshly-constructed
`GuardrailConfig(id=1)` object — which is never None, since `id=1` was
passed to the constructor — instead of checking whether a row existed at
all. The Python-side column defaults are only applied on flush, so the
in-memory object's other fields stayed unset. The frontend's SecurityTab
then did `cfg.mode_per_checkpoint[checkpoint]` on `null`, throwing and
blanking the whole page (no error boundary existed at the time).
"""

from __future__ import annotations


def test_security_config_has_usable_defaults_on_a_fresh_install(admin_client):
    resp = admin_client.get("/api/admin/config/security")
    assert resp.status_code == 200
    data = resp.json()

    assert data["provider"] is not None
    assert isinstance(data["enabled_checkpoints"], list) and data["enabled_checkpoints"]
    assert isinstance(data["mode_per_checkpoint"], dict) and data["mode_per_checkpoint"]
    # every enabled checkpoint must have a mode, or the frontend's per-checkpoint lookup breaks again
    for checkpoint in data["enabled_checkpoints"]:
        assert checkpoint in data["mode_per_checkpoint"]

    # RAG relevance gate: off by default -- this demo's default is
    # unfiltered top-k retrieval on purpose (see RAG_DESIGN.md), the gate
    # is an opt-in an SE turns on to show the mitigated contrast.
    assert data["rag_relevance_gate_enabled"] is False
    assert data["rag_relevance_threshold"] == 25

    # Lakera project ID isn't a secret (unlike the API key) -- it must come
    # back as a usable default (empty string, not missing/null) so the
    # frontend can seed its input from it.
    assert data["lakera_project_id"] == ""


def test_security_config_persists_across_requests(admin_client):
    first = admin_client.get("/api/admin/config/security").json()
    second = admin_client.get("/api/admin/config/security").json()
    assert first == second


def test_rag_relevance_gate_round_trips_through_put_and_get(admin_client):
    resp = admin_client.put(
        "/api/admin/config/security",
        json={"rag_relevance_gate_enabled": True, "rag_relevance_threshold": 60},
    )
    assert resp.status_code == 200

    data = admin_client.get("/api/admin/config/security").json()
    assert data["rag_relevance_gate_enabled"] is True
    assert data["rag_relevance_threshold"] == 60


def test_lakera_project_id_round_trips_through_put_and_get(admin_client):
    """Regression test: the project ID (unlike the API key) isn't a secret
    and must be readable back after saving -- it was previously write-only,
    so it appeared to vanish every time the admin left and returned to the
    Security tab."""
    resp = admin_client.put(
        "/api/admin/config/security",
        json={"provider": "lakera", "lakera_project_id": "proj-abc123"},
    )
    assert resp.status_code == 200

    data = admin_client.get("/api/admin/config/security").json()
    assert data["lakera_project_id"] == "proj-abc123"
