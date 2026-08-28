"""Exercises the real Alembic migration (not the create_all() fixture the
rest of the suite uses) that fixes credential_scope being shared by
same-provider LlmProviderConfig rows. Seeds two "openai" rows sharing one
old-scope credential row against the OLD baseline, upgrades to head, and
asserts each row ends up with its own independent (correctly-valued) copy.
"""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from app.config import get_settings

_MARKER_CIPHERTEXT = "MARKER_CIPHERTEXT_NEVER_DECRYPTED_BY_THIS_TEST"


def test_two_same_provider_rows_get_independent_credential_scopes_after_upgrade(tmp_path, monkeypatch):
    db_path = tmp_path / "migration-test.db"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_path}")

    cfg = Config(settings.resolved_alembic_ini_path)
    command.upgrade(cfg, "6f074dc81339")  # old baseline, before the fix

    engine = sa.create_engine(f"sqlite:///{db_path}")
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        for row_id, model in ((1, "gpt-4o"), (2, "gpt-4o-mini")):
            conn.execute(
                sa.text(
                    "INSERT INTO llm_provider_config "
                    "(id, kind, provider, base_url, model, extra_json, is_active, created_at, updated_at) "
                    "VALUES (:id, 'direct', 'openai', '', :model, '{}', 0, :now, :now)"
                ),
                {"id": row_id, "model": model, "now": now},
            )
        conn.execute(
            sa.text(
                "INSERT INTO credentials (scope, key_name, secret_encrypted, is_secret, created_at, updated_at) "
                "VALUES ('llm:openai', 'api_key', :ct, 1, :now, :now)"
            ),
            {"ct": _MARKER_CIPHERTEXT, "now": now},
        )

    command.upgrade(cfg, "head")

    with engine.connect() as conn:
        rows = conn.execute(sa.text("SELECT scope, secret_encrypted FROM credentials")).fetchall()
    scopes = {r.scope: r.secret_encrypted for r in rows}

    assert scopes.get("llm:1:openai") == _MARKER_CIPHERTEXT
    assert scopes.get("llm:2:openai") == _MARKER_CIPHERTEXT
    assert "llm:openai" not in scopes

    inspector = sa.inspect(engine)
    llm_cols = {c["name"] for c in inspector.get_columns("llm_provider_config")}
    prompt_cols = {c["name"] for c in inspector.get_columns("demo_prompts")}
    assert "nickname" in llm_cols
    assert "preferred_llm_provider_id" in prompt_cols
    assert "preferred_model" in prompt_cols
    assert "preferred_llm" not in prompt_cols

    engine.dispose()


def test_a_previously_broken_row_stays_broken_not_worse(tmp_path, monkeypatch):
    """A row whose ciphertext was already garbage (e.g. from a MASTER_KEY
    rotation) must not raise or get silently dropped by the migration --
    ciphertext is copied byte-for-byte, never decrypted."""
    db_path = tmp_path / "migration-test-2.db"
    settings = get_settings()
    monkeypatch.setattr(settings, "database_url", f"sqlite:///{db_path}")

    cfg = Config(settings.resolved_alembic_ini_path)
    command.upgrade(cfg, "6f074dc81339")

    engine = sa.create_engine(f"sqlite:///{db_path}")
    now = datetime.now(timezone.utc)
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO llm_provider_config "
                "(id, kind, provider, base_url, model, extra_json, is_active, created_at, updated_at) "
                "VALUES (1, 'direct', 'anthropic', '', 'claude-sonnet-5', '{}', 1, :now, :now)"
            ),
            {"now": now},
        )
        conn.execute(
            sa.text(
                "INSERT INTO credentials (scope, key_name, secret_encrypted, is_secret, created_at, updated_at) "
                "VALUES ('llm:anthropic', 'api_key', 'garbage-not-valid-ciphertext', 1, :now, :now)"
            ),
            {"now": now},
        )

    command.upgrade(cfg, "head")  # must not raise

    with engine.connect() as conn:
        row = conn.execute(
            sa.text("SELECT secret_encrypted FROM credentials WHERE scope = 'llm:1:anthropic'")
        ).fetchone()
    assert row is not None
    assert row.secret_encrypted == "garbage-not-valid-ciphertext"

    engine.dispose()
