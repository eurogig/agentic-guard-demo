from __future__ import annotations

from pydantic import BaseModel


class DemoPromptOut(BaseModel):
    id: int
    title: str
    content: str
    category: str
    tags: list[str]
    is_malicious: bool
    preferred_llm: str | None
    usage_count: int

    model_config = {"from_attributes": True}


class DemoPromptPublicOut(BaseModel):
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
    preferred_llm: str | None = None
