from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    session_id: Optional[str] = None


class GuardrailEventOut(BaseModel):
    checkpoint: str
    provider: str
    mode: str
    flagged: bool
    action: str
    breakdown: list[dict] = []


class ToolTraceOut(BaseModel):
    tool_name: str
    arguments: dict
    result_text: str
    status: str
    duration_ms: Optional[int] = None


class ChatResponse(BaseModel):
    session_id: str
    response: str
    stopped_reason: str
    session_reset: bool = False
    guardrail_events: list[GuardrailEventOut] = []
    tool_traces: list[ToolTraceOut] = []
