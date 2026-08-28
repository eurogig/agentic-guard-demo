#!/bin/sh
# Migrate-then-serve: applies any pending Alembic migrations before
# starting the actual command (uvicorn by default, or `python -m app.cli
# create-admin` etc. if overridden). This is the container-native home for
# the "migrate before serving" step that's deliberately NOT run
# automatically on every FastAPI app import (see app/db/migrate.py) --
# that would also fire during test collection and migrate a real DB as a
# side effect of running pytest. A container entrypoint has no such
# ambiguity: it only runs when the container actually starts.
set -e

echo "Applying database migrations..."
python -m app.cli migrate

echo "Seeding default demo content (idempotent)..."
python -m app.cli seed-demo

exec "$@"
