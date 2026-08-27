"""Shared helpers for anything that speaks the OpenAI Chat Completions wire
format: direct OpenAI, Azure OpenAI, and any OpenAI-compatible gateway
(LiteLLM/Kong/OpenRouter/CSP gateways). Kept in one place so the
request/response shaping isn't duplicated three times and so a wire-format
quirk fix applies everywhere at once.
"""

from __future__ import annotations

import json
from typing import Any, Optional

from app.llm.base import LLMMessage, LLMResponse, ToolCall, ToolSpec

# Model-family prefixes that reject a non-default `temperature` value.
_NO_CUSTOM_TEMPERATURE_PREFIXES = ("gpt-5", "o1", "o3", "o4")


def temperature_quirk(model: str, requested: Optional[float]) -> Optional[float]:
    if requested is None:
        return None
    if any(model.startswith(p) for p in _NO_CUSTOM_TEMPERATURE_PREFIXES):
        return None
    return requested


def to_openai_messages(messages: list[LLMMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "assistant" and m.tool_calls:
            out.append(
                {
                    "role": "assistant",
                    "content": m.content,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
                        }
                        for tc in m.tool_calls
                    ],
                }
            )
        elif m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id, "content": m.content or ""})
        else:
            out.append({"role": m.role, "content": m.content or ""})
    return out


def to_openai_tools(tools: Optional[list[ToolSpec]]) -> Optional[list[dict[str, Any]]]:
    if not tools:
        return None
    return [
        {
            "type": "function",
            "function": {"name": t.name, "description": t.description, "parameters": t.input_schema},
        }
        for t in tools
    ]


def from_openai_completion(raw: dict[str, Any]) -> LLMResponse:
    choice = raw["choices"][0]
    message = choice.get("message", {})
    finish_reason = choice.get("finish_reason", "stop")
    tool_calls: list[ToolCall] = []
    for tc in message.get("tool_calls") or []:
        fn = tc.get("function", {})
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {}
        tool_calls.append(ToolCall(id=tc.get("id", ""), name=fn.get("name", ""), arguments=args))
    normalized_finish = "tool_calls" if tool_calls else finish_reason
    return LLMResponse(
        content=message.get("content"),
        tool_calls=tool_calls,
        finish_reason=normalized_finish,
        raw=raw,
    )
