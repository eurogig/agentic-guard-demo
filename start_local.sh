#!/usr/bin/env bash
# One-command local dev startup: checks prerequisites, sets up the backend
# venv, applies migrations, creates the admin user (first run only), seeds
# demo content, then launches both the backend and frontend dev servers.
#
# Secrets (MASTER_KEY, JWT_SECRET, ADMIN_SETUP_TOKEN) are NEVER written to
# a file by this script -- that would violate the same rule already
# documented in backend/app/config.py ("[secrets] are intentionally NOT
# loaded from .env ... per org policy they must be injected as real
# process environment variables at launch ... never persisted to any
# file"). If they're already exported in your shell (e.g. from your own
# password manager's CLI integration), this script reuses them, which is
# how you get persistence across runs -- previously-stored encrypted API
# keys only decrypt if MASTER_KEY matches what encrypted them. If they're
# not set, fresh ones are generated for this session only and printed so
# you can save them yourself.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$REPO_ROOT/backend"
FRONTEND_DIR="$REPO_ROOT/frontend"
BACKEND_PORT=8010
FRONTEND_PORT=5173

BACKEND_PID=""

cleanup() {
  if [ -n "$BACKEND_PID" ] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo ""
    echo "Stopping backend (pid $BACKEND_PID)..."
    kill "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "== Agentic Guard Demo: local startup =="
echo ""

# ---- 1. Prerequisites ----

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 not found on PATH. Install Python 3.11+ first." >&2
  exit 1
fi
PYTHON_VERSION="$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')"
PYTHON_MAJOR="$(echo "$PYTHON_VERSION" | cut -d. -f1)"
PYTHON_MINOR="$(echo "$PYTHON_VERSION" | cut -d. -f2)"
if [ "$PYTHON_MAJOR" -lt 3 ] || { [ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 11 ]; }; then
  echo "ERROR: Python 3.11+ required (found $PYTHON_VERSION). See backend/pyproject.toml." >&2
  exit 1
fi

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "ERROR: node/npm not found on PATH. Install Node.js first." >&2
  exit 1
fi

for port_name_pair in "$BACKEND_PORT:backend" "$FRONTEND_PORT:frontend"; do
  port="${port_name_pair%%:*}"
  name="${port_name_pair##*:}"
  if command -v lsof >/dev/null 2>&1 && lsof -i ":$port" >/dev/null 2>&1; then
    echo "WARNING: port $port (for the $name) already has something listening on it." >&2
    echo "         If that's an old run of this script, stop it first; otherwise this run will fail to bind." >&2
  fi
done

if command -v thv >/dev/null 2>&1; then
  if ! thv list >/dev/null 2>&1; then
    echo "NOTE: ToolHive (thv) is installed but 'thv list' failed -- MCP tools may not work until it's running."
  fi
else
  echo "NOTE: ToolHive (thv) not found on PATH -- that's fine for a basic chat/RAG demo, but MCP tool servers"
  echo "      (Fetch, Filesystem, etc.) need it. See the Setup tab in the admin console once running."
fi

echo ""

# ---- 2. Secrets: session-only, never written to disk ----

GENERATED_SECRETS=0
if [ -z "${MASTER_KEY:-}" ]; then
  MASTER_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export MASTER_KEY
  GENERATED_SECRETS=1
fi
if [ -z "${JWT_SECRET:-}" ]; then
  JWT_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export JWT_SECRET
  GENERATED_SECRETS=1
fi
if [ -z "${ADMIN_SETUP_TOKEN:-}" ]; then
  ADMIN_SETUP_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(16))')"
  export ADMIN_SETUP_TOKEN
  GENERATED_SECRETS=1
fi

if [ "$GENERATED_SECRETS" -eq 1 ]; then
  echo "Generated new session secrets (not saved anywhere by this script):"
  echo "  MASTER_KEY=$MASTER_KEY"
  echo "  JWT_SECRET=$JWT_SECRET"
  echo "  ADMIN_SETUP_TOKEN=$ADMIN_SETUP_TOKEN"
  echo ""
  echo "  If you want ALREADY-STORED encrypted API keys to keep working next time you run this"
  echo "  script, save MASTER_KEY somewhere (e.g. your password manager) and export it yourself"
  echo "  before the next run -- otherwise a fresh key means they won't decrypt."
  echo ""
else
  echo "Reusing MASTER_KEY/JWT_SECRET/ADMIN_SETUP_TOKEN already exported in this shell."
  echo ""
fi

# ---- 3. Backend setup ----

cd "$BACKEND_DIR"
if [ ! -d ".venv" ]; then
  echo "Creating backend virtualenv..."
  python3 -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate

echo "Installing backend dependencies (fast no-op if already up to date)..."
pip install -q -e ".[dev]"

echo "Applying database migrations..."
python -m app.cli migrate

echo "Ensuring an admin user exists..."
if python -m app.cli create-admin --username admin --setup-token "$ADMIN_SETUP_TOKEN"; then
  echo "  (created — you set the passphrase just now)"
else
  echo "  (admin user already exists — skipping)"
fi

echo "Seeding demo content (idempotent)..."
python -m app.cli seed-demo

echo ""

# ---- 4. Launch ----

echo "Starting backend on http://localhost:$BACKEND_PORT ..."
uvicorn app.main:app --reload --port "$BACKEND_PORT" &
BACKEND_PID=$!
sleep 2

echo "Starting frontend on http://localhost:$FRONTEND_PORT ..."
echo ""
echo "== Ready =="
echo "  Admin console: http://localhost:$FRONTEND_PORT/admin/login"
echo "  Public demo:   http://localhost:$FRONTEND_PORT/"
echo "  Backend logs:  console below, and $REPO_ROOT/data/app.log"
echo "  Press Ctrl+C to stop both servers."
echo ""

cd "$FRONTEND_DIR"
npm install --silent
npm run dev
