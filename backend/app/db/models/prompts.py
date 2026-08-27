from __future__ import annotations

from sqlalchemy import JSON, Boolean, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin


class DemoPrompt(Base, TimestampMixin):
    """Canned prompt library surfaced as chat-widget autocomplete, so SEs
    can quickly trigger benign or adversarial demo scenarios."""

    __tablename__ = "demo_prompts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    tags: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_malicious: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    preferred_llm: Mapped[str] = mapped_column(String(128), nullable=True)
    usage_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
