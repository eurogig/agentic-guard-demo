from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from app.guardrails.base import GuardrailResult


@dataclass
class ToolTrace:
    tool_name: str
    arguments: dict[str, Any]
    result_text: str
    status: str  # "ok" | "error" | "blocked"
    guardrail_result: Optional[GuardrailResult] = None
    duration_ms: Optional[int] = None


@dataclass
class AgentResult:
    session_id: str
    response: str
    tool_traces: list[ToolTrace] = field(default_factory=list)
    guardrail_events: list[GuardrailResult] = field(default_factory=list)
    stopped_reason: str = "final_answer"  # "final_answer" | "max_iterations" | "timeout" | "blocked_input"
    session_reset: bool = False  # True when the prior session existed but had gone idle past the timeout
