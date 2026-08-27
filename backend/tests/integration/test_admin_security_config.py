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


def test_security_config_persists_across_requests(admin_client):
    first = admin_client.get("/api/admin/config/security").json()
    second = admin_client.get("/api/admin/config/security").json()
    assert first == second
