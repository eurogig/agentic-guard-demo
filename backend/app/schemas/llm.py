"""Admin LLM config DTOs. `LlmProviderConfigOut` never includes the API
key — only `has_api_key: bool`. Setting/rotating a key is a separate
write-only field on the update model. This is the structural fix for the
old app's `GET /api/config` leaking `openai_api_key` in plaintext."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class LlmProviderConfigOut(BaseModel):
    id: int
    kind: str
    provider: str
    nickname: Optional[str]
    base_url: str
    model: str
    temperature: Optional[float]
    extra_json: dict
    is_active: bool
    has_api_key: bool


class LlmProviderConfigCreate(BaseModel):
    kind: str  # "direct" | "gateway"
    provider: str
    nickname: Optional[str] = None
    base_url: str = ""
    model: str
    temperature: Optional[float] = None
    extra_json: dict = {}
    api_key: Optional[str] = None  # write-only; never echoed back
    is_active: bool = False


class LlmProviderConfigUpdate(BaseModel):
    """`kind`/`provider` are deliberately not editable here -- they determine
    credential-scope and dispatch semantics; a real provider swap is a
    delete + recreate, not an edit."""

    nickname: Optional[str] = None
    base_url: Optional[str] = None
    model: Optional[str] = None
    temperature: Optional[float] = None
    extra_json: Optional[dict] = None
    api_key: Optional[str] = None  # write-only; rotates the stored credential if provided
