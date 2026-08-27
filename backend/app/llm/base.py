"""LLM provider abstraction.

Every concrete provider (direct OpenAI/Azure/Anthropic, or a generic
OpenAI-compatible gateway such as LiteLLM/Kong/OpenRouter/a CSP gateway)
implements this ABC. Callers (the agent loop, RAG seed-pack generation)
depend only on `LLMProvider` — never on a vendor SDK directly — so adding a
new gateway is a new small class plus a config row, not a change to
business logic.

Vendor/model quirks (e.g. the OpenAI `gpt-5`/`o1` family rejecting a
non-default `temperature`) are isolated inside `normalize_temperature()` on
the relevant provider, so callers never special-case a model name string.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMMessage:
    role: str  # "system" | "user" | "assistant" | "tool"
    content: Optional[str] = None
    tool_call_id: Optional[str] = None
    tool_name: Optional[str] = None
    tool_calls: Optional[list[ToolCall]] = None  # set on an assistant message that requested tool calls


@dataclass
class LLMResponse:
    content: Optional[str]
    tool_calls: list[ToolCall]
    finish_reason: str  # "stop" | "tool_calls" | "length" | "error"
    raw: dict = field(default_factory=dict)  # vendor payload for debugging; must never contain secrets


class LLMProvider(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: list[LLMMessage],
        tools: Optional[list[ToolSpec]],
        model: str,
        temperature: Optional[float],
    ) -> LLMResponse: ...

    @abstractmethod
    def supports_tools(self, model: str) -> bool: ...

    def normalize_temperature(self, model: str, requested: Optional[float]) -> Optional[float]:
        """Default: pass through unchanged. Override for vendor/model quirks."""
        return requested

    async def embed(self, texts: list[str], model: str) -> list[list[float]]:
        """Default: unsupported. Override on providers that offer an
        embeddings API (OpenAI, Azure OpenAI, most OpenAI-compatible
        gateways). Anthropic has no embeddings endpoint, so it deliberately
        does not override this — RAG requires an embeddings-capable active
        LLM provider, which the RAG admin tab should surface clearly rather
        than failing deep inside ingestion."""
        raise NotImplementedError(f"{type(self).__name__} does not support embeddings")
