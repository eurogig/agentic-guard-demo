from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_aware(dt: datetime) -> datetime:
    """SQLite doesn't preserve tzinfo across a round trip even for
    `DateTime(timezone=True)` columns — it silently hands back a naive
    datetime. Every timestamp in this app is written via `utcnow()` (UTC),
    so a naive value read back is safely assumed to already be UTC. Without
    this, comparing a freshly computed `utcnow()` against a value just read
    from the DB raises `TypeError: can't subtract offset-naive and
    offset-aware datetimes` under SQLite (this is silent on Postgres, which
    does preserve tzinfo — so the bug wouldn't surface until this ran
    against a Postgres deployment, or wouldn't surface AT ALL until the
    exact code path that does this subtraction actually ran, which is
    exactly what happened here)."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
