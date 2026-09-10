from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class CheckPoint(str, Enum):
    INPUT = "input"
    TOOL_CALL = "tool_call"  # a proposed tool call, screened BEFORE it executes
    TOOL_RESULT = "tool_result"
    TOOL_DEFINITION = "tool_definition"  # a tool's name/description, screened at registration/discovery time
    OUTPUT = "output"
    RAG_INGESTION = "rag_ingestion"


class Mode(str, Enum):
    BLOCK = "block"
    MONITOR = "monitor"


@dataclass
class GuardrailResult:
    flagged: bool
    breakdown: list[dict[str, Any]] = field(default_factory=list)  # normalized detector hits, vendor-agnostic
    raw: dict[str, Any] = field(default_factory=dict)
    checkpoint: CheckPoint = CheckPoint.INPUT
    mode: Mode = Mode.MONITOR
    provider: str = "none"
    action: str = "passed"  # "passed" | "blocked" | "logged_only" | "disabled_for_demo"


class GuardrailProvider(ABC):
    """`context` is intentionally an open dict rather than a fixed schema,
    since providers vary in what they can use. By convention (populated by
    app/agent/loop.py), it may include:
      - "session_id": str
      - "messages": list[app.llm.base.LLMMessage] — the running conversation
        so far, so a context-aware provider (e.g. Lakera's current Guard API,
        which screens the last interaction using earlier turns as framing —
        see lakera_provider.py) can do better than screening `content` in
        isolation. Providers that don't use this should ignore it.
      - "tools": list[app.llm.base.ToolSpec] — tool definitions available in
        this turn, for providers that factor tool schemas into detection.
      - "tool_calls": list[app.llm.base.ToolCall] — the tool call(s) the
        model just proposed, for CheckPoint.TOOL_CALL only (populated
        before those calls ever execute). A context-aware provider builds
        the real assistant-message-with-tool_calls shape from this rather
        than treating the proposed call as plain text.
    """

    @property
    @abstractmethod
    def name(self) -> str: ...

    @abstractmethod
    async def check(self, checkpoint: CheckPoint, content: str, context: dict[str, Any]) -> GuardrailResult: ...
