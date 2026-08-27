"""Covers the config -> concrete LLMProvider dispatch logic — the actual
wiring code connecting the LLM admin tab's saved config to a real provider
instance, previously only 30% covered."""

from __future__ import annotations

import pytest

from app.db.models.app_config import Credential
from app.db.models.llm import LlmProviderConfig
from app.llm.anthropic_provider import AnthropicProvider
from app.llm.azure_openai_provider import AzureOpenAIProvider
from app.llm.factory import NoActiveLlmProviderError, get_active_config, get_llm_provider
from app.llm.gateway_provider import GatewayProvider
from app.llm.openai_provider import OpenAIProvider


def test_raises_when_no_active_provider(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    with pytest.raises(NoActiveLlmProviderError):
        get_active_config(db)
    db.close()


@pytest.mark.parametrize(
    "provider_name,expected_class",
    [("openai", OpenAIProvider), ("anthropic", AnthropicProvider)],
)
def test_dispatches_direct_providers(app_and_client, provider_name, expected_class):
    _, _, session_local = app_and_client
    db = session_local()
    cfg = LlmProviderConfig(kind="direct", provider=provider_name, model="m", is_active=True)
    db.add(cfg)
    db.flush()
    Credential.set_value(db, cfg.credential_scope, "api_key", "a-fake-test-value")
    db.commit()

    provider = get_llm_provider(db)

    assert isinstance(provider, expected_class)
    db.close()


def test_dispatches_azure_with_deployment_routing(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    cfg = LlmProviderConfig(
        kind="direct",
        provider="azure_openai",
        model="gpt-4o",
        is_active=True,
        extra_json={"azure_endpoint": "https://x.openai.azure.com", "deployment_name": "my-deploy"},
    )
    db.add(cfg)
    db.flush()
    Credential.set_value(db, cfg.credential_scope, "api_key", "a-fake-test-value")
    db.commit()

    provider = get_llm_provider(db)

    assert isinstance(provider, AzureOpenAIProvider)
    db.close()


def test_direct_provider_without_api_key_raises_friendly_error(app_and_client):
    # The vendor SDKs (OpenAI, Anthropic) raise their own exception type for
    # a missing key at construction time -- this must be caught and
    # translated before it becomes an unhandled 500 for what's actually a
    # routine "you haven't finished setting this up yet" admin mistake.
    _, _, session_local = app_and_client
    db = session_local()
    db.add(LlmProviderConfig(kind="direct", provider="openai", model="m", is_active=True))
    db.commit()

    with pytest.raises(NoActiveLlmProviderError, match="No API key"):
        get_llm_provider(db)
    db.close()


def test_dispatches_gateway_provider_with_base_url(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    db.add(
        LlmProviderConfig(
            kind="gateway", provider="litellm", model="gpt-4o", base_url="http://127.0.0.1:4000", is_active=True
        )
    )
    db.commit()

    provider = get_llm_provider(db)

    assert isinstance(provider, GatewayProvider)
    db.close()


def test_decrypts_credential_for_the_active_providers_scope(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    cfg = LlmProviderConfig(kind="direct", provider="openai", model="m", is_active=True)
    db.add(cfg)
    db.flush()
    Credential.set_value(db, cfg.credential_scope, "api_key", "a-fake-test-value")
    db.commit()

    provider = get_llm_provider(db)

    assert isinstance(provider, OpenAIProvider)
    assert provider._client.api_key == "a-fake-test-value"
    db.close()


def test_creating_a_new_active_provider_via_the_admin_router_deactivates_the_others(admin_client):
    # get_active_config()/get_llm_provider() use .one_or_none(), which raises
    # MultipleResultsFound if two rows are ever active at once -- so this
    # invariant has to be enforced by the router (see create_llm_config in
    # admin_config.py), not left to the DB schema.
    first = admin_client.post(
        "/api/admin/config/llm", json={"kind": "direct", "provider": "openai", "model": "a", "is_active": True}
    ).json()
    second = admin_client.post(
        "/api/admin/config/llm", json={"kind": "direct", "provider": "anthropic", "model": "b", "is_active": True}
    ).json()

    configs = {c["id"]: c["is_active"] for c in admin_client.get("/api/admin/config/llm").json()}
    assert configs[first["id"]] is False
    assert configs[second["id"]] is True
