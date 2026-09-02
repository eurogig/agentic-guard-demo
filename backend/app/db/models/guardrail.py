from __future__ import annotations

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin

DEFAULT_CHECKPOINTS = ["input", "output", "tool_result", "rag_ingestion", "tool_call", "tool_definition"]
DEFAULT_MODE_PER_CHECKPOINT = {
    "input": "block",
    "output": "block",
    "tool_result": "monitor",
    "rag_ingestion": "monitor",
    # Same rationale as tool_result/rag_ingestion: default to visibility
    # first (an SE flips either to "block" live to show the enforced case).
    "tool_call": "monitor",
    "tool_definition": "monitor",
}


class GuardrailConfig(Base, TimestampMixin):
    """Singleton row (id=1). provider="none" is a first-class, fully
    supported option (see app/guardrails/noop_provider.py) — "no guardrail"
    is not a special-cased null-check scattered through business logic."""

    __tablename__ = "guardrail_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    provider: Mapped[str] = mapped_column(String(32), default="none", nullable=False)
    enabled_checkpoints: Mapped[list] = mapped_column(JSON, default=lambda: list(DEFAULT_CHECKPOINTS))
    mode_per_checkpoint: Mapped[dict] = mapped_column(JSON, default=lambda: dict(DEFAULT_MODE_PER_CHECKPOINT))
    # Opt-in relevance gate for semantic RAG retrieval -- OFF by default,
    # deliberately: this demo's default behavior surfaces whatever the
    # top-k semantic search returns regardless of relevance, as a realistic
    # over-retrieval scenario to show, not an oversight. See RAG_DESIGN.md.
    rag_relevance_gate_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    rag_relevance_threshold: Mapped[int] = mapped_column(Integer, default=25, nullable=False)  # min similarity, 0-100


class GuardrailEvent(Base, TimestampMixin):
    """Replaces the old app's module-level global mutable state
    (`_last_lakera_result`) that broke under concurrent users/workers.
    Every check is persisted here and fetched per-request/session instead."""

    __tablename__ = "guardrail_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("sessions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    checkpoint: Mapped[str] = mapped_column(String(32), nullable=False)  # CheckPoint value
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    mode: Mapped[str] = mapped_column(String(16), nullable=False)  # "block" | "monitor"
    flagged: Mapped[bool] = mapped_column(Boolean, nullable=False)
    breakdown_json: Mapped[dict] = mapped_column(JSON, default=dict)
    action_taken: Mapped[str] = mapped_column(String(16), nullable=False)  # "passed"|"blocked"|"logged_only"
