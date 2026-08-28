from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    session_id: Optional[str] = None
    # If this message was sent by selecting a demo-prompt suggestion, and
    # that prompt has a preferred provider/model, it's applied as a
    # PER-REQUEST override for just this one call -- never a persisted
    # change to which provider is globally active. See
    # app/llm/factory.py's override_config_id.
    prompt_id: Optional[int] = None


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
    # For demo narration: which provider/model actually answered this turn
    # (relevant when a prompt's preference overrode the normally-active
    # provider for just this one call).
    answered_by_provider: Optional[str] = None
    answered_by_model: Optional[str] = None
