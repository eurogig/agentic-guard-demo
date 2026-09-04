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

All six original build phases are done — auth/DB, chat + LLM abstraction,
guardrail abstraction, RAG, MCP + agent loop + ToolHive/Docker tool
backends, and the full React admin console + public landing page — plus
several rounds of follow-on work since: an Agent Behavior tab (system
prompt + safety limits, split out of Branding), config export/import, an
opt-in RAG relevance gate, two additional guardrail checkpoints
(`TOOL_CALL` pre-execution screening and `TOOL_DEFINITION` registration-time
screening), Ollama support for fully offline/local demos, and a Setup tab
with onboarding steps. Real Alembic migrations are wired up (`python -m
app.cli migrate`). Run `cd backend && pytest` for the current test count
(intentionally not hardcoded here — it drifted stale before). CI runs both
backend and frontend on every PR.

## Quickstart (local demo)

```bash
./start_local.sh
```

Checks prerequisites (Python 3.11+, Node/npm), sets up the backend venv,
applies migrations, creates the first admin user (interactive passphrase
prompt, first run only — safe to re-run afterward, it detects an existing
admin and skips), seeds demo content, and launches both the backend and
frontend dev servers. Ctrl+C stops both cleanly.

**Secrets** (`MASTER_KEY`, `JWT_SECRET`, `ADMIN_SETUP_TOKEN`) are never
written to a file by this script or by the app itself — that's a hard
rule, not an oversight (see `backend/app/config.py`'s docstring). If
they're already exported in your shell, the script reuses them; if not,
it generates fresh ones for this session and prints them so you can save
them yourself (e.g. in a password manager) if you want previously-stored
encrypted API keys to keep decrypting on your next run — a fresh
`MASTER_KEY` means they won't.

**Logs**: forensic output (every guardrail decision, tool call, and chat
turn's start/end) streams to the console and to `data/app.log` — `tail -f
data/app.log` during a live demo shows the same trail the admin UI's trace
overlay does, without needing to alt-tab to the browser.

Then open `http://localhost:5173/admin/login`, sign in with the admin
account you just created — the **Setup** tab (shown by default) has a
full walkthrough — and configure at least one LLM provider under the
**LLM** tab before trying the chat widget on the public landing page (`/`).

<details>
<summary>Or run it by hand (separate backend/frontend terminals)</summary>

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

export MASTER_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export JWT_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export ADMIN_SETUP_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(16))')"

cp ../.env.example ../.env

python -m app.cli create-admin --username admin --setup-token "$ADMIN_SETUP_TOKEN"
python -m app.cli seed-demo

uvicorn app.main:app --reload --port 8010
```

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173, proxies /api to :8010
```

(Port 8010 rather than FastAPI's usual 8000 default — deliberately, so this can run
side-by-side with the predecessor demo on 8000. `frontend/vite.config.ts`'s proxy
target must match whatever port you actually launch uvicorn on.)

</details>

### Running a demo

1. **LLM tab** — add a provider. Most Check Point demo boxes won't have a
   direct OpenAI/Anthropic key; point the "Gateway" option at your
   LiteLLM/Kong/OpenRouter endpoint instead (see `app/llm/gateway_provider.py`).
2. **Branding tab** — set the business name, hero copy/image, theme, and the
   three feature cards for whichever fictitious customer you're demoing as.
3. **Security tab** — pick a guardrail provider (AI Agent Security or none) and set
   block vs. monitor per checkpoint (input, output, tool result, tool call,
   tool definition, RAG ingestion). The session idle-timeout here also
   controls when a chat conversation resets on its own.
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
  `GatewayProvider`, one implementation covering LiteLLM/Kong/OpenRouter/
  Ollama/any OpenAI-compatible gateway via config).
- `backend/app/guardrails/` — guardrail vendor abstraction + the single
  `service.run()` call site used at all six checkpoints (input, output,
  tool call, tool result, tool definition, RAG ingestion).
- `backend/app/agent/` — the iterating multi-tool agent loop and
  conversation persistence (with idle-timeout reset).
- `backend/app/mcp_client/` — official `mcp` SDK client wrapper + the
  discovery/execution registry.
- `backend/app/mcp_runtime/` — the ToolHive/Docker tool-execution backend
  abstraction.
- `backend/app/db/models/` — SQLAlchemy models; `app_config.py` documents
  the public-config/secret-vault split that fixes the old app's key-leak bug.
- `backend/app/routers/` — FastAPI routers; everything under `admin_*` is
  auth-gated at the router level; `admin_transfer.py` is the config
  export/import path.
- `backend/app/logging_config.py` — forensic console/file logging, see
  "Logs" above.
- `backend/alembic/` — migrations; see "Migrations" above.
- `frontend/` — React/TS admin console (`src/pages/AdminConsole.tsx` +
  `src/components/admin/`, including the Agent Behavior, Setup, and
  Import/Export tabs) and the public landing page + chat widget
  (`src/pages/LandingPage.tsx`, `src/components/ChatWidget.tsx`).

## Known gaps / deliberately deferred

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
