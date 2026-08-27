from __future__ import annotations

from typing import Optional

from openai import AsyncAzureOpenAI

from app.llm._openai_wire import from_openai_completion, temperature_quirk, to_openai_messages, to_openai_tools
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolSpec


class AzureOpenAIProvider(LLMProvider):
    """Direct Azure OpenAI (its own auth/deployment-routing conventions,
    isolated here so `agent/loop.py` never needs to know they differ from
    plain OpenAI). Most Check Point demo boxes won't have credentials for
    this reachable directly — the far more common path internally is
    GatewayProvider pointed at a self-hosted LiteLLM/Kong instance in front
    of Azure OpenAI (see gateway_provider.py) — but this class exists for
    anyone who does have direct access."""

    def __init__(self, api_key: str, endpoint: str, api_version: str, deployment: str):
        self._client = AsyncAzureOpenAI(api_key=api_key, azure_endpoint=endpoint, api_version=api_version)
        self._deployment = deployment

    def supports_tools(self, model: str) -> bool:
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
            # Azure routes by deployment name, not the raw model string.
            "model": self._deployment or model,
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
        # Azure also routes embeddings by deployment name, which may differ
        # from the chat deployment — callers pass the embeddings deployment
        # name in as `model` (see rag/ingest.py's embedding-model resolution).
        response = await self._client.embeddings.create(model=model, input=texts)
        return [item.embedding for item in response.data]
