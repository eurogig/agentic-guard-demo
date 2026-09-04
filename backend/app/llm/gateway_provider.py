from __future__ import annotations

from typing import Optional

from openai import AsyncOpenAI

from app.llm._openai_wire import from_openai_completion, temperature_quirk, to_openai_messages, to_openai_tools
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolSpec


class GatewayProvider(LLMProvider):
    """A single implementation for any OpenAI-Chat-Completions-compatible
    gateway: LiteLLM, Kong AI Gateway, OpenRouter, a CSP-native gateway, or a
    local Ollama instance (http://localhost:11434/v1 — Ollama's own
    OpenAI-compat shim, no API key required). All of these are reached the
    same way — a `base_url` + optional bearer token — so adding a new one is
    a new `llm_provider_config` row, not new code.

    This is how Check Point's internal Azure OpenAI (non-standard wire
    format) is reached today: point this at a self-hosted LiteLLM instance
    that fronts it. The app does not manage the gateway's lifecycle
    (no auto-bootstrapping a LiteLLM/Postgres container the way the old app
    did) — it assumes the gateway is already running and just calls it.

    `extra_headers` covers gateway-specific auth/routing quirks (e.g. some
    gateways want an `x-api-key` or a routing header) without needing a new
    provider class per vendor.
    """

    def __init__(self, base_url: str, api_key: str, extra_headers: Optional[dict[str, str]] = None):
        if not base_url:
            raise ValueError("GatewayProvider requires a base_url (e.g. your LiteLLM/Kong/OpenRouter endpoint)")
        self._client = AsyncOpenAI(base_url=base_url, api_key=api_key or "unused", default_headers=extra_headers or {})

    def supports_tools(self, model: str) -> bool:
        # Most gateways proxy tool-calling support through from the underlying
        # model; assume yes and let a real error surface if a specific
        # gateway/model combo truly can't do it.
        return True

    def normalize_temperature(self, model: str, requested: Optional[float]) -> Optional[float]:
        return temperature_quirk(model, requested)

    async def chat(
        self,
        messages: list[LLMMessage],
        tools: Optional[list[ToolSpec]],
        model: str,
        temperature: Optional[float],
    ) -> LLMResponse:
        kwargs = {
            "model": model,
            "messages": to_openai_messages(messages),
        }
        openai_tools = to_openai_tools(tools)
        if openai_tools:
            kwargs["tools"] = openai_tools
        norm_temp = self.normalize_temperature(model, temperature)
        if norm_temp is not None:
            kwargs["temperature"] = norm_temp

        response = await self._client.chat.completions.create(**kwargs)
        return from_openai_completion(response.model_dump())

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        response = await self._client.embeddings.create(model=model, input=texts)
        return [item.embedding for item in response.data]

    async def list_models(self) -> list[str]:
        """Live model discovery via the SDK's own OpenAI-compatible
        /v1/models call -- every gateway this class targets (LiteLLM, Kong,
        OpenRouter, generic-compatible) implements this endpoint."""
        response = await self._client.models.list()
        return sorted(m.id for m in response.data)
