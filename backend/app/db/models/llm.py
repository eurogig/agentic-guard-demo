from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin


class LlmProviderConfig(Base, TimestampMixin):
    """One row per configured LLM endpoint. `is_active` marks the one used
    by chat/agent/RAG right now; keeping inactive rows around lets an admin
    pre-configure several (e.g. a direct OpenAI key AND a gateway pointed at
    Check Point's internal Azure OpenAI) and flip between them without
    re-entering credentials.

    kind="direct"  -> provider in {"openai", "azure_openai", "anthropic"}
    kind="gateway" -> provider in {"litellm", "openrouter", "kong", "generic_openai_compatible", "ollama"}
                      all handled by the single GatewayProvider implementation,
                      since they all speak an OpenAI-Chat-Completions-compatible
                      wire format — see app/llm/gateway_provider.py. "ollama" is
                      a local, unauthenticated instance (base_url typically
                      http://localhost:11434/v1) rather than a remote gateway,
                      but the wire format and live /v1/models discovery are
                      identical, so no separate provider class is needed.

    Secrets (API key / bearer token) live in `credentials` under
    scope=f"llm:{id}:{provider}" (direct) or f"llm:gateway:{id}:{provider}"
    (gateway), key_name="api_key". Never stored on this row. Scoped by the
    row's own id, not just its provider type -- two rows of the same
    provider (e.g. two "openai" configs with different keys) must never
    share a credential. An earlier version of this scope omitted the id,
    which meant same-provider rows silently clobbered/shared one another's
    stored key; see the migration that introduced this fix for the data
    re-keying this required.
    """

    __tablename__ = "llm_provider_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # "direct" | "gateway"
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    # Optional admin-facing label to distinguish multiple rows of the same
    # provider (e.g. "Prod OpenAI key" vs "Personal OpenAI key") -- falls
    # back to "{provider} ({kind})" in the UI when unset.
    nickname: Mapped[str] = mapped_column(String(128), nullable=True)
    base_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)  # gateway kind only
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    temperature: Mapped[float] = mapped_column(Float, nullable=True)
    extra_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    @property
    def credential_scope(self) -> str:
        return f"llm:{self.id}:{self.provider}" if self.kind == "direct" else f"llm:gateway:{self.id}:{self.provider}"

    @property
    def display_name(self) -> str:
        return self.nickname or f"{self.provider} ({self.kind})"
