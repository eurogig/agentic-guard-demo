"""Check Point / Lakera Guard integration.

IMPORTANT: Lakera's Guard API changed since the original demo was built —
it now accepts the full conversation (`messages`, OpenAI-chat-shaped,
including `tool_calls` on assistant messages and `tool`-role results) plus
a `tools` array of function definitions, and screens the *last* interaction
in that conversation while earlier turns provide contextual framing rather
than being re-screened each time. See https://docs.lakera.ai/docs/api/guard.

That means for TOOL_RESULT checks in particular, sending just the isolated
tool-result string (as older single-message-guard integrations did) throws
away exactly the context the new API is designed to use — a poisoned tool
result is far easier for Lakera to catch when it can see the surrounding
conversation and the tool's declared schema, not just the raw text in
isolation. `check()` therefore prefers `context["messages"]` /
`context["tools"]` (populated by app/agent/loop.py from the live
conversation) when available.

Per the loop's documented invariant (see agent/loop.py), `context["messages"]`
is always the conversation BEFORE the content currently being screened —
never including it — so this provider appends `content` itself as the
trailing message (with the right role for the checkpoint) rather than
assuming it's already present. Callers with no running conversation yet
(e.g. RAG ingestion scanning a document chunk before any chat has happened)
simply omit "messages", and the trailing message becomes the whole request.
"""

from __future__ import annotations

from typing import Any, Optional

import httpx

from app.guardrails.base import CheckPoint, GuardrailProvider, GuardrailResult
from app.llm._openai_wire import to_openai_messages, to_openai_tools
from app.llm.base import LLMMessage, ToolCall, ToolSpec

_LAKERA_URL = "https://api.lakera.ai/v2/guard"


class LakeraProvider(GuardrailProvider):
    def __init__(self, api_key: str, project_id: str = ""):
        self._api_key = api_key
        self._project_id = project_id

    @property
    def name(self) -> str:
        return "lakera"

    _TRAILING_ROLE = {
        CheckPoint.INPUT: "user",
        CheckPoint.TOOL_CALL: "assistant",
        CheckPoint.OUTPUT: "assistant",
        CheckPoint.TOOL_RESULT: "tool",
        CheckPoint.TOOL_DEFINITION: "user",
        CheckPoint.RAG_INGESTION: "user",
    }

    async def check(self, checkpoint: CheckPoint, content: str, context: dict[str, Any]) -> GuardrailResult:
        messages: Optional[list[LLMMessage]] = context.get("messages")
        tools: Optional[list[ToolSpec]] = context.get("tools")
        proposed_tool_calls: Optional[list[ToolCall]] = context.get("tool_calls")

        if checkpoint == CheckPoint.TOOL_CALL and proposed_tool_calls:
            # The proposed call(s) must reach Lakera as a real tool_calls
            # array on the assistant message (per their Guard API), not as
            # plain text -- reuse the existing OpenAI-wire renderer rather
            # than hand-rolling that shape a second time.
            trailing_message: dict[str, Any] = to_openai_messages(
                [LLMMessage(role="assistant", content=content or None, tool_calls=proposed_tool_calls)]
            )[0]
        else:
            trailing_message = {"role": self._TRAILING_ROLE[checkpoint], "content": content}
            if checkpoint == CheckPoint.TOOL_RESULT and context.get("tool_call_id"):
                trailing_message["tool_call_id"] = context["tool_call_id"]

        payload_messages = (to_openai_messages(messages) if messages else []) + [trailing_message]
        payload: dict[str, Any] = {"messages": payload_messages, "breakdown": True}
        if tools:
            openai_tools = to_openai_tools(tools)
            if openai_tools:
                payload["tools"] = openai_tools
        if self._project_id:
            payload["project_id"] = self._project_id

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                _LAKERA_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        flagged = bool(data.get("flagged", False))
        breakdown = [
            {
                "detector_type": item.get("detector_type"),
                "detected": item.get("detected", item.get("result") == "l4_confident"),
                "confidence": item.get("confidence"),
            }
            for item in data.get("breakdown", [])
        ]
        return GuardrailResult(
            flagged=flagged,
            breakdown=breakdown,
            raw=data,
            checkpoint=checkpoint,
            provider=self.name,
            # mode/action are filled in by guardrail_service.run(), which knows the
            # per-checkpoint policy; this provider only reports what it detected.
        )
