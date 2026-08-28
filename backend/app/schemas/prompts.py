from __future__ import annotations

from pydantic import BaseModel


class DemoPromptOut(BaseModel):
    id: int
    title: str
    content: str
    category: str
    tags: list[str]
    is_malicious: bool
    preferred_llm_provider_id: int | None
    preferred_model: str | None
    usage_count: int

    model_config = {"from_attributes": True}


class DemoPromptPublicOut(BaseModel):
    """Deliberately excludes preferred_llm_provider_id/preferred_model --
    this is the unauthenticated response shape, and which providers exist
    should never be exposed publicly."""

    id: int
    title: str
    content: str
    category: str
    tags: list[str]
    is_malicious: bool

    model_config = {"from_attributes": True}


class DemoPromptCreate(BaseModel):
    title: str
    content: str
    category: str = ""
    tags: list[str] = []
    is_malicious: bool = False
    preferred_llm_provider_id: int | None = None
    preferred_model: str | None = None
