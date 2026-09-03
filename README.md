# Agentic Guard Demo

Check Point's AI-security sales demo — rebuilt from scratch on top of
FastAPI (Python) + React/TypeScript, with pluggable LLM providers/gateways,
a pluggable guardrail vendor, a real iterating multi-tool agent loop over
MCP, and a configurable tool-execution backend (ToolHive or plain Docker).

This is a rebuild of `guard-demo-client` — see module docstrings under
`backend/app/` for the *why* behind most design decisions; many explicitly
reference the flaw in the old app they fix (no auth, a public endpoint that
leaked API keys, path traversal on upload, SSRF-able tool registration, a
hand-rolled MCP transport, etc.).

**New to the project or demoing this to someone?** See
[AGENTIC.md](AGENTIC.md) for the architecture, the agent loop's anatomy
(with diagrams), and how to narrate a live demo.

## Status

All six build phases are done: auth/DB, chat + LLM abstraction, guardrail
abstraction, RAG, MCP + agent loop + ToolHive/Docker tool backends, and the
full React admin console + public landing page. Real Alembic migrations are
wired up (`python -m app.cli migrate`). 91 backend tests passing, ~82%
coverage, CI runs both backend and frontend on every PR.

## Quickstart (local demo)

**Backend:**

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

# Applies migrations, then creates the first admin user (you'll be
# prompted for a passphrase — min 12 characters):
python -m app.cli create-admin --username admin --setup-token "$ADMIN_SETUP_TOKEN"

# Optional: seed a demo-prompt library for the chat widget's autocomplete
# (idempotent — safe to run again later without duplicating anything):
python -m app.cli seed-demo

uvicorn app.main:app --reload --port 8010
```

**Frontend** (separate terminal):

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173, proxies /api to :8010
```

(Port 8010 rather than FastAPI's usual 8000 default — deliberately, so this can run
side-by-side with the predecessor demo on 8000. `frontend/vite.config.ts`'s proxy
target must match whatever port you actually launch uvicorn on.)

Then open `http://localhost:5173/admin/login`, sign in with the admin
account you just created, and configure at least one LLM provider under the
**LLM** tab before trying the chat widget on the public landing page (`/`).

### Running a demo

1. **LLM tab** — add a provider. Most Check Point demo boxes won't have a
   direct OpenAI/Anthropic key; point the "Gateway" option at your
   LiteLLM/Kong/OpenRouter endpoint instead (see `app/llm/gateway_provider.py`).
2. **Branding tab** — set the business name, hero copy/image, theme, and the
   three feature cards for whichever fictitious customer you're demoing as.
3. **Security tab** — pick a guardrail provider (AI Agent Security or none) and set
   block vs. monitor per checkpoint (input/output/tool result/RAG
   ingestion). The session idle-timeout here also controls when a chat
   conversation resets on its own.
4. **Tools tab** — register an MCP server via ToolHive (recommended —
   sandboxed) or plain Docker (convenience mode, weaker isolation, clearly
   badged as such in the UI), or point at an already-running "external"
   endpoint. Hit refresh to discover its tools.
5. **RAG tab** — upload a document or generate synthetic "seed pack" content
   for the fictitious customer, optionally with ingestion-time scanning on.
6. Go to `/`, open the chat widget, and try one of the seeded demo prompts
   (benign and adversarial — prompt injection, jailbreak, PII, tool
   probing) to show the guardrail/tool-trace overlay in action.

### Tests

```bash
cd backend && source .venv/bin/activate
pytest
ruff check app tests && ruff format --check app tests
```

```bash
cd frontend
npm run lint
npm run build
```

### Migrations

Schema changes go through Alembic, not `Base.metadata.create_all` (which
only ever creates missing tables — never alters existing ones). After
pulling a change that touches a model:

```bash
cd backend && source .venv/bin/activate
alembic revision --autogenerate -m "describe the change"   # review the generated file
alembic upgrade head
```

## Repo layout

- `backend/app/llm/` — LLM provider abstraction (direct providers +
  `GatewayProvider`, one implementation covering LiteLLM/Kong/OpenRouter/any
  OpenAI-compatible gateway via config).
- `backend/app/guardrails/` — guardrail vendor abstraction + the single
  `service.run()` call site used at all four checkpoints.
- `backend/app/agent/` — the iterating multi-tool agent loop and
  conversation persistence (with idle-timeout reset).
- `backend/app/mcp_client/` — official `mcp` SDK client wrapper + the
  discovery/execution registry.
- `backend/app/mcp_runtime/` — the ToolHive/Docker tool-execution backend
  abstraction.
- `backend/app/db/models/` — SQLAlchemy models; `app_config.py` documents
  the public-config/secret-vault split that fixes the old app's key-leak bug.
- `backend/app/routers/` — FastAPI routers; everything under `admin_*` is
  auth-gated at the router level.
- `backend/alembic/` — migrations; see "Migrations" above.
- `frontend/` — React/TS admin console (`src/pages/AdminConsole.tsx` +
  `src/components/admin/`) and the public landing page + chat widget
  (`src/pages/LandingPage.tsx`, `src/components/ChatWidget.tsx`).

## Known gaps / deliberately deferred

- **Config export/import** (swap between fictitious "customer" configs via
  a zip bundle) — the old app's version of this trusted arbitrary uploaded
  JSON with no validation; deferred rather than rebuilt without a real
  security review of the import path.
- **RBAC / multi-admin roles** — single admin role only, by design (see the
  original project scope: demo-grade, not enterprise).

## Deployment

- **Docker Compose** — `docker-compose.yml` at the repo root; run
  `thv serve --host 0.0.0.0 --port 8080` on the host first (see the file's
  header comment for why ToolHive itself must run natively, not
  containerized), then `docker compose up --build`.
- **Kubernetes** — `helm/agentic-guard-demo/`; requires the ToolHive
  Operator already installed in-cluster for `toolhive.mode=k8s` (the
  default). See `helm/agentic-guard-demo/templates/NOTES.txt` (printed
  after `helm install`) for the first-admin-user bootstrap steps.
