from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models.app_config import Credential
from app.db.models.llm import LlmProviderConfig
from app.llm.base import LLMProvider


class NoActiveLlmProviderError(RuntimeError):
    pass


def get_active_config(db: Session, override_config_id: int | None = None) -> LlmProviderConfig:
    """`override_config_id`, when given, resolves to that specific row
    regardless of `is_active` -- used for a per-request LLM override (e.g.
    a demo prompt calibrated for a specific provider/model), never a
    persisted mutation of which provider is globally active."""
    if override_config_id is not None:
        cfg = db.get(LlmProviderConfig, override_config_id)
        if cfg is None:
            raise NoActiveLlmProviderError(f"Preferred provider {override_config_id} for this prompt no longer exists.")
        return cfg
    cfg = db.query(LlmProviderConfig).filter_by(is_active=True).one_or_none()
    if cfg is None:
        raise NoActiveLlmProviderError("No active LLM provider is configured. Set one up in the LLM admin tab.")
    return cfg


def get_llm_provider(db: Session, override_config_id: int | None = None) -> LLMProvider:
    cfg = get_active_config(db, override_config_id)
    api_key = Credential.get_value(db, cfg.credential_scope, "api_key") or ""

    if cfg.kind == "direct":
        if not api_key:
            # Direct vendor SDKs (OpenAI, Anthropic) raise their own
            # exception type for a missing key, which would otherwise
            # surface as an unhandled 500 instead of the same friendly
            # "no active provider" 503 an admin sees for a wholly
            # unconfigured setup. Gateway mode is exempt: GatewayProvider
            # already tolerates a blank key for auth-free/header-based
            # gateways.
            raise NoActiveLlmProviderError(f"No API key configured for {cfg.provider!r}. Add one in the LLM admin tab.")
        if cfg.provider == "openai":
            from app.llm.openai_provider import OpenAIProvider

            return OpenAIProvider(api_key=api_key)
        if cfg.provider == "azure_openai":
            from app.llm.azure_openai_provider import AzureOpenAIProvider

            return AzureOpenAIProvider(
                api_key=api_key,
                endpoint=cfg.extra_json.get("azure_endpoint", ""),
                api_version=cfg.extra_json.get("api_version", "2024-06-01"),
                deployment=cfg.extra_json.get("deployment_name", cfg.model),
            )
        if cfg.provider == "anthropic":
            from app.llm.anthropic_provider import AnthropicProvider

            return AnthropicProvider(api_key=api_key)
        raise NoActiveLlmProviderError(f"Unknown direct provider {cfg.provider!r}")

    if cfg.kind == "gateway":
        from app.llm.gateway_provider import GatewayProvider

        return GatewayProvider(
            base_url=cfg.base_url,
            api_key=api_key,
            extra_headers=cfg.extra_json.get("extra_headers", {}),
        )

    raise NoActiveLlmProviderError(f"Unknown provider kind {cfg.kind!r}")
