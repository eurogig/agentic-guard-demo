"""Runs Alembic migrations programmatically. Called both by `app.cli` (the
one-time admin-creation step) and by the FastAPI app factory on startup, so
the schema is brought up to date no matter how the app is launched — this
is the direct fix for two live incidents earlier in this project where a
column was added to a model but the running dev DB was never migrated to
match, causing every request touching that table to 500.
"""

from __future__ import annotations

from pathlib import Path

from alembic.config import Config

from alembic import command

_BACKEND_DIR = Path(__file__).resolve().parent.parent.parent


def run_migrations() -> None:
    cfg = Config(str(_BACKEND_DIR / "alembic.ini"))
    command.upgrade(cfg, "head")
