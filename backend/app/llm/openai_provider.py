from __future__ import annotations

from typing import Optional

from openai import AsyncOpenAI

from app.llm._openai_wire import from_openai_completion, temperature_quirk, to_openai_messages, to_openai_tools
from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolSpec


class OpenAIProvider(LLMProvider):
    """Direct calls to api.openai.com — for teams with their own OpenAI key."""

    def __init__(self, api_key: str):
        self._client = AsyncOpenAI(api_key=api_key)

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
