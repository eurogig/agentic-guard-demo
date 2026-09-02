"""Admin-only agent-behavior settings -- system prompt plus the agent
loop's safety limits (see app/agent/loop.py). All three live on the same
AppConfig row; grouped here (and on their own admin tab) rather than
scattered across Branding (marketing content) or nowhere at all."""

from __future__ import annotations

from pydantic import BaseModel


class AgentBehaviorOut(BaseModel):
    system_prompt: str
    agent_max_iterations: int
    agent_timeout_seconds: int


class AgentBehaviorUpdate(BaseModel):
    system_prompt: str | None = None
    agent_max_iterations: int | None = None
    agent_timeout_seconds: int | None = None
