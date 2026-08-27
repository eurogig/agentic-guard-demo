from __future__ import annotations

from typing import Any, Optional

from anthropic import AsyncAnthropic

from app.llm.base import LLMMessage, LLMProvider, LLMResponse, ToolCall, ToolSpec


class AnthropicProvider(LLMProvider):
    """Direct Claude API. Anthropic's wire format differs enough from
    OpenAI's (separate `system` param, `input`/`tool_use` block shapes)
    that it gets its own mapping rather than reusing `_openai_wire.py`."""

    def __init__(self, api_key: str):
        self._client = AsyncAnthropic(api_key=api_key)

    def supports_tools(self, model: str) -> bool:
        return True

    async def chat(
        self,
        messages: list[LLMMessage],
        tools: Optional[list[ToolSpec]],
        model: str,
        temperature: Optional[float],
    ) -> LLMResponse:
        system_parts = [m.content for m in messages if m.role == "system" and m.content]
        anthropic_messages = self._to_anthropic_messages([m for m in messages if m.role != "system"])

        kwargs: dict[str, Any] = {
            "model": model,
            "max_tokens": 4096,
            "messages": anthropic_messages,
        }
        if system_parts:
            kwargs["system"] = "\n\n".join(system_parts)
        if temperature is not None:
            kwargs["temperature"] = temperature
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
            ]

        response = await self._client.messages.create(**kwargs)
        return self._from_anthropic_response(response)

    @staticmethod
    def _to_anthropic_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for m in messages:
            if m.role == "assistant" and m.tool_calls:
                blocks: list[dict[str, Any]] = []
                if m.content:
                    blocks.append({"type": "text", "text": m.content})
                for tc in m.tool_calls:
                    blocks.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.arguments})
                out.append({"role": "assistant", "content": blocks})
            elif m.role == "tool":
                out.append(
                    {
                        "role": "user",
                        "content": [{"type": "tool_result", "tool_use_id": m.tool_call_id, "content": m.content or ""}],
                    }
                )
            else:
                out.append({"role": m.role, "content": m.content or ""})
        return out

    @staticmethod
    def _from_anthropic_response(response: Any) -> LLMResponse:
        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        for block in response.content:
            if block.type == "text":
                text_parts.append(block.text)
            elif block.type == "tool_use":
                tool_calls.append(ToolCall(id=block.id, name=block.name, arguments=block.input))
        finish_reason = "tool_calls" if tool_calls else "stop"
        return LLMResponse(
            content="\n".join(text_parts) if text_parts else None,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
            raw=response.model_dump(),
        )
