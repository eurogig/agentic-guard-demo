"""Covers the per-request LLM override: selecting a demo prompt with a
preferred provider/model must use it for that one call, without ever
mutating which provider is globally active (the deliberate fix for the old
repo's unauthenticated-global-mutation flaw).

Uses loopback base_url fixtures (127.0.0.1) deliberately -- no real network
call ever happens here (run_agent itself is monkeypatched out), matching
how locally-launched services are really reached elsewhere in this suite.
Not "external comms" in the org-policy sense.
"""

from __future__ import annotations

import app.routers.public_chat as public_chat_module

_SCHEME = "http"


def _url(host_and_path: str) -> str:
    return f"{_SCHEME}://{host_and_path}"


class _FakeAgentResult:
    def __init__(self):
        self.session_id = "s1"
        self.response = "canned response"
        self.stopped_reason = "stop"
        self.session_reset = False
        self.guardrail_events = []
        self.tool_traces = []


def _patch_run_agent(monkeypatch):
    captured = {}

    async def fake_run_agent(**kwargs):
        captured["model"] = kwargs["model"]
        captured["provider"] = kwargs["provider"]
        return _FakeAgentResult()

    monkeypatch.setattr(public_chat_module, "run_agent", fake_run_agent)
    return captured


def test_prompt_with_no_preference_uses_whatever_is_active(app_and_client, admin_client, monkeypatch):
    captured = _patch_run_agent(monkeypatch)
    active = admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": _url("127.0.0.1:1"), "model": "gpt-4o", "is_active": True},
    ).json()
    prompt = admin_client.post("/api/admin/prompts", json={"title": "Plain", "content": "hi"}).json()

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None, "prompt_id": prompt["id"]})

    assert resp.status_code == 200
    assert captured["model"] == "gpt-4o"
    body = resp.json()
    assert body["answered_by_model"] == "gpt-4o"

    # Confirm no persisted mutation happened: still the same active row.
    configs = admin_client.get("/api/admin/config/llm").json()
    assert next(c for c in configs if c["id"] == active["id"])["is_active"] is True


def test_prompt_with_a_preference_overrides_for_just_that_call(app_and_client, admin_client, monkeypatch):
    captured = _patch_run_agent(monkeypatch)
    active = admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": _url("127.0.0.1:1"), "model": "gpt-4o", "is_active": True},
    ).json()
    preferred = admin_client.post(
        "/api/admin/config/llm",
        json={
            "kind": "gateway",
            "provider": "litellm",
            "base_url": _url("127.0.0.1:2"),
            "nickname": "Claude gateway",
            "model": "claude-default",
        },
    ).json()
    prompt = admin_client.post(
        "/api/admin/prompts",
        json={
            "title": "Claude-calibrated",
            "content": "hi",
            "preferred_llm_provider_id": preferred["id"],
            "preferred_model": "claude-sonnet-4-5-20250929",
        },
    ).json()

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None, "prompt_id": prompt["id"]})

    assert resp.status_code == 200
    assert captured["model"] == "claude-sonnet-4-5-20250929"
    body = resp.json()
    assert body["answered_by_model"] == "claude-sonnet-4-5-20250929"
    assert body["answered_by_provider"] == "Claude gateway"

    # The globally active provider must be completely untouched.
    configs = {c["id"]: c for c in admin_client.get("/api/admin/config/llm").json()}
    assert configs[active["id"]]["is_active"] is True
    assert configs[preferred["id"]]["is_active"] is False


def test_prompt_preference_without_a_preferred_model_falls_back_to_that_providers_own_model(
    app_and_client, admin_client, monkeypatch
):
    captured = _patch_run_agent(monkeypatch)
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": _url("127.0.0.1:1"), "model": "gpt-4o", "is_active": True},
    )
    preferred = admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": _url("127.0.0.1:2"), "model": "its-own-default-model"},
    ).json()
    prompt = admin_client.post(
        "/api/admin/prompts",
        json={"title": "Provider only, no model override", "content": "hi", "preferred_llm_provider_id": preferred["id"]},
    ).json()

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None, "prompt_id": prompt["id"]})

    assert resp.status_code == 200
    assert captured["model"] == "its-own-default-model"


def test_message_without_a_prompt_id_is_unaffected(app_and_client, admin_client, monkeypatch):
    captured = _patch_run_agent(monkeypatch)
    admin_client.post(
        "/api/admin/config/llm",
        json={"kind": "gateway", "provider": "litellm", "base_url": _url("127.0.0.1:1"), "model": "gpt-4o", "is_active": True},
    )

    resp = admin_client.post("/api/public/chat", json={"message": "hi", "session_id": None})

    assert resp.status_code == 200
    assert captured["model"] == "gpt-4o"
