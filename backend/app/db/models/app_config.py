"""The credential/config split that fixes the old app's public-endpoint key leak.

`Credential` is the ONLY table that ever holds secret material, always
AES-256-GCM-encrypted (see app.security.crypto), and MUST NEVER be
serialized into any API response — not even to an authenticated admin.
Admin "has this secret been set?" UIs use `has_value`/`Credential.exists_for`,
never the decrypted value.

`AppConfig` holds only public-safe branding/behavior fields. No credential
columns are permitted on this model, ever — that constraint is what made
`GET /api/config` safe to expose publicly in the old app's design but wasn't
actually enforced there. Here it's enforced by construction: there is no
column on this table capable of holding a secret.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import JSON, Boolean, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, Session, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin
from app.security.crypto import decrypt_from_b64, encrypt_to_b64

DEFAULT_FEATURES = [
    {
        "title": "Real-Time Prompt Injection Defense",
        "description": "Every user message and AI response is screened before it ever reaches your model or your users.",
    },
    {
        "title": "Agentic Tool Governance",
        "description": "Sandbox, audit, and control every tool your AI assistant is allowed to call.",
    },
    {
        "title": "Full Visibility & Audit Trail",
        "description": "See exactly what was flagged, blocked, or allowed — and why — for every conversation.",
    },
]


class Credential(Base, TimestampMixin):
    """Secret vault. `scope` groups a credential to what it's for, e.g.
    'llm:openai', 'llm:gateway:litellm', 'guardrail:lakera'. `key_name`
    distinguishes multiple values within a scope, e.g. 'api_key' vs
    'project_id' (project_id isn't always secret, but colocating it with
    its credential scope avoids splitting one vendor's config across two
    tables just because one field happens to be sensitive)."""

    __tablename__ = "credentials"
    __table_args__ = (UniqueConstraint("scope", "key_name", name="uq_credentials_scope_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    key_name: Mapped[str] = mapped_column(String(64), nullable=False)
    secret_encrypted: Mapped[str] = mapped_column(Text, nullable=False)  # base64(nonce||ciphertext+tag)
    is_secret: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    @classmethod
    def set_value(cls, db: Session, scope: str, key_name: str, value: str, is_secret: bool = True) -> "Credential":
        row = db.query(cls).filter_by(scope=scope, key_name=key_name).one_or_none()
        encrypted = encrypt_to_b64(value)
        if row is None:
            row = cls(scope=scope, key_name=key_name, secret_encrypted=encrypted, is_secret=is_secret)
            db.add(row)
        else:
            row.secret_encrypted = encrypted
            row.is_secret = is_secret
        db.flush()
        return row

    @classmethod
    def get_value(cls, db: Session, scope: str, key_name: str) -> Optional[str]:
        row = db.query(cls).filter_by(scope=scope, key_name=key_name).one_or_none()
        if row is None:
            return None
        return decrypt_from_b64(row.secret_encrypted)

    @classmethod
    def exists_for(cls, db: Session, scope: str, key_name: str) -> bool:
        return db.query(cls.id).filter_by(scope=scope, key_name=key_name).first() is not None

    @classmethod
    def delete_scope(cls, db: Session, scope: str) -> None:
        db.query(cls).filter_by(scope=scope).delete()


class AppConfig(Base, TimestampMixin):
    """Singleton row (id=1). Public-safe only — see module docstring.
    Never add a credential/secret column here."""

    __tablename__ = "app_config"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    business_name: Mapped[str] = mapped_column(String(200), default="Acme Corp", nullable=False)
    tagline: Mapped[str] = mapped_column(String(400), default="", nullable=False)
    hero_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    hero_image_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    logo_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    theme: Mapped[str] = mapped_column(String(32), default="blue", nullable=False)
    # Landing-page hero CTA button — clicking it opens the chat widget.
    cta_text: Mapped[str] = mapped_column(String(64), default="Talk to an Expert", nullable=False)
    # The "triplet of features" section below the hero. Always exactly 3 items
    # in the UI (that's the layout), but stored as JSON rather than 6 flat
    # columns so the shape can change later without a migration.
    features_json: Mapped[list] = mapped_column(JSON, default=lambda: list(DEFAULT_FEATURES), nullable=False)
    system_prompt: Mapped[str] = mapped_column(Text, default="You are a helpful assistant.", nullable=False)
    # Agent-loop safety limits, tunable live from the Setup/Security admin tab
    # so an SE can crank iterations up for an elaborate multi-tool demo.
    agent_max_iterations: Mapped[int] = mapped_column(Integer, default=6, nullable=False)
    agent_timeout_seconds: Mapped[int] = mapped_column(Integer, default=45, nullable=False)
    # A session whose last activity is older than this starts a fresh
    # conversation on the next message rather than reloading stale history —
    # there was previously no expiry at all (a session lived forever once
    # created). See app/agent/history.py for the reset logic.
    session_idle_timeout_minutes: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    @classmethod
    def get_singleton(cls, db: Session) -> "AppConfig":
        row = db.get(cls, 1)
        if row is None:
            row = cls(id=1)
            db.add(row)
            db.flush()
        return row
