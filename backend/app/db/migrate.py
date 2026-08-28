"""Runs Alembic migrations programmatically. Called by every `app.cli`
subcommand (create-admin, reset-password, migrate, seed-demo) and by the
Docker entrypoint before starting uvicorn -- this is the direct fix for
two live incidents earlier in this project where a column was added to a
model but the running dev DB was never migrated to match, causing every
request touching that table to 500.

NOT called automatically by the FastAPI app itself on startup (e.g. a
plain local `uvicorn app.main:app --reload`) -- after pulling a schema
change, run `python -m app.cli migrate` yourself before restarting a
locally-run dev server, or you'll hit exactly the incident this module was
written to prevent.

The alembic.ini path comes from settings.resolved_alembic_ini_path rather
than a `Path(__file__)`-relative guess: that guess only holds up for an
editable install (`pip install -e .`, where `__file__` still points at the
real source tree) — a real `pip install .` into site-packages, which is
what a production-style Docker image build does, breaks it. The Docker
image sets ALEMBIC_INI_PATH explicitly instead of relying on the fallback.
"""

from __future__ import annotations

from alembic.config import Config

from alembic import command
from app.config import get_settings


def run_migrations() -> None:
    cfg = Config(get_settings().resolved_alembic_ini_path)
    command.upgrade(cfg, "head")
