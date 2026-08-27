# Agentic Guard Demo

Check Point's AI-security sales demo — rebuilt from scratch on top of
FastAPI (Python) + React/TypeScript, with pluggable LLM providers/gateways,
a pluggable guardrail vendor, a real iterating multi-tool agent loop over
MCP, and a configurable tool-execution backend (ToolHive or plain Docker).

This is a rebuild of `guard-demo-client`; see `docs/` (TODO) or the design
rationale inline in module docstrings — most modules explain *why* they're
shaped the way they are relative to the old app, not just what they do.

## Status

Actively being built out in phases (see the project plan). Currently
implemented:

- **Phase 0 — Auth, DB, scaffolding**: argon2id + JWT admin auth enforced
  at the router level, AES-256-GCM-encrypted credential vault fully
  separated from public-safe branding config, Alembic-ready SQLAlchemy
  models, CI (lint + tests).
- **Phase 1 — Chat + LLM abstraction**: `LLMProvider` interface with direct
  OpenAI/Azure OpenAI/Anthropic implementations and a generic
  OpenAI-compatible `GatewayProvider` (covers LiteLLM/Kong/OpenRouter/CSP
  gateways via config, not per-vendor code). Real cross-request
  conversation memory.
- **Phase 2 — Guardrail abstraction**: `GuardrailProvider` interface with
  Check Point/Lakera and no-op implementations, a single
  `guardrail_service.run()` call site used at every checkpoint
  (input/output/tool_result/rag_ingestion) with per-checkpoint block vs.
  monitor policy.
- **The agent loop** (`app/agent/loop.py`) already supports the full
  iterating multi-tool-call state machine end to end (tested with fakes) —
  it just has no real tools wired in yet. That's Phase 4 (MCP + ToolHive/
  Docker runtime backends), still to come, along with RAG (Phase 3) and the
  React admin console (Phase 5).

## Backend quickstart

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

# Secrets are never read from a file — export them directly (see
# .env.example for the exact commands and what each one is for):
export MASTER_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ADMIN_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(16))')"

# Copy the non-secret template and adjust if needed:
cp ../.env.example ../.env

# Create the first admin user (creates the sqlite DB under ../data/ too):
python -m app.cli create-admin --username admin --setup-token "$ADMIN_SETUP_TOKEN"

uvicorn app.main:app --reload --port 8000
```

Run tests:

```bash
cd backend && source .venv/bin/activate
pytest
ruff check app tests && ruff format --check app tests
```

## Repo layout

See the module docstrings under `backend/app/` for the "why," and the
project plan for the full architecture. Short version:

- `backend/app/llm/` — LLM provider abstraction (direct + gateway).
- `backend/app/guardrails/` — guardrail vendor abstraction + the single
  `service.run()` call site used at all four checkpoints.
- `backend/app/agent/` — the iterating multi-tool agent loop and
  conversation persistence.
- `backend/app/mcp_runtime/`, `backend/app/mcp_client/` — tool-execution
  backend abstraction (ToolHive/Docker) and the official MCP SDK client
  (Phase 4).
- `backend/app/db/models/` — SQLAlchemy models; `app_config.py` in
  particular documents the public-config/secret-vault split that fixes the
  old app's key-leak bug.
- `backend/app/routers/` — FastAPI routers; everything under `admin_*` is
  auth-gated at the router level.
- `frontend/` — React/TS admin console + public landing page (Phase 5, not
  yet built).
