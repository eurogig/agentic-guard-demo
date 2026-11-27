# Agentic Guard Demo

Agentic Guard Demo is a local-first demonstration of security controls for
AI applications. It combines a FastAPI backend, a React admin console and
chat experience, configurable LLM and guardrail providers, retrieval-augmented
generation (RAG), and an MCP agent that can call tools across multiple steps.

The project is designed for demos and experimentation. It makes security
decisions visible: administrators can configure guardrail behavior, inspect
tool and guardrail traces, and compare protections such as RAG relevance
filtering. See [AGENTIC.md](AGENTIC.md) for the architecture and demo
narration, and [RAG_DESIGN.md](RAG_DESIGN.md) for the RAG behavior and its
deliberate demo defaults.

## What it includes

- **LLM providers:** OpenAI, Azure OpenAI, Anthropic, Ollama, and
  OpenAI-compatible gateways such as LiteLLM.
- **Guardrails:** configurable provider and per-checkpoint block or monitor
  modes for user input, model output, tool calls, tool results, tool
  definitions, and RAG ingestion.
- **Agent and tools:** multi-turn MCP tool calling with ToolHive, Docker, or
  externally hosted MCP servers.
- **RAG:** document ingestion and retrieval, with an optional relevance gate
  that can be enabled in the Security tab.
- **Admin console:** setup guidance, provider and tool configuration,
  branding, prompts, security settings, and configuration export/import.
- **Persistence:** SQLite by default for local use; PostgreSQL can be
  configured for deployments.

## Run locally

### Requirements

- Python 3.11 or newer
- Node.js and npm
- Docker is needed for Docker-backed tools. ToolHive (`thv`) is optional for
  basic chat and RAG, and required for ToolHive-backed tools.

From the repository root, run:

```bash
./start_local.sh
```

The script creates a backend virtual environment, installs backend and
frontend dependencies, applies database migrations, creates the initial
admin account on first run, seeds demo prompts and tool configuration, and
starts both development servers. It prompts you to set the admin passphrase
when creating that account. Press `Ctrl+C` to stop the servers.

Open these local URLs:

- Admin console: <http://localhost:5173/admin/login>
- Public demo: <http://localhost:5173/>
- Backend API: <http://localhost:8010>

Log in to the admin console and follow the **Setup** tab. Configure an LLM
provider in the **LLM** tab before sending chat messages. Tool servers are
optional for a basic chat demo; see the Setup tab to configure ToolHive or
another MCP runtime.

### Secrets and local data

The startup script generates `MASTER_KEY`, `JWT_SECRET`, and
`ADMIN_SETUP_TOKEN` for the current run if they are not already exported in
your shell. It prints generated values but does not save them. Export and
store `MASTER_KEY` securely if you need credentials encrypted by a previous
run to remain readable; changing it makes those saved credentials
undecryptable. The app's SQLite database, logs, and tool data are stored
under the ignored `data/` directory.

For configuration details and environment variables, see [.env.example](.env.example)
and [backend/app/config.py](backend/app/config.py). Non-secret settings can
be loaded from the root `.env` file; the three secrets above must be exported
in the process environment. The example file documents settings but
intentionally contains no secret values.

## Deploy

- **Docker Compose:** see [docker-compose.yml](docker-compose.yml). ToolHive
  integration requires running `thv serve --host 0.0.0.0 --port 8080` on the
  host before starting Compose. Set required secrets in the process
  environment; see the Compose file and `.env.example` for details.
- **Kubernetes:** see the [Helm chart](helm/agentic-guard-demo/) and its
  install notes. The default ToolHive runtime requires the ToolHive Operator
  to be installed separately.

For non-disposable deployments, provide secrets through an appropriate
secret manager, use TLS, and review the security behavior and limitations
described in [AGENTIC.md](AGENTIC.md) and [RAG_DESIGN.md](RAG_DESIGN.md).

## Development

Backend setup and checks:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ruff check app tests
ruff format --check app tests
pytest
```

Frontend setup and checks:

```bash
cd frontend
npm ci
npm run lint
npm run build
```

CI runs these backend and frontend checks on pushes to `main` and on pull
requests. Database schema changes use Alembic migrations; see
[backend/app/db/migrate.py](backend/app/db/migrate.py) and the existing
files under `backend/alembic/versions/`.

## Project map

- `backend/app/agent/` — agent loop, prompt construction, and history
- `backend/app/guardrails/` — guardrail providers and checkpoint service
- `backend/app/llm/` — LLM provider implementations
- `backend/app/mcp_client/` and `backend/app/mcp_runtime/` — MCP discovery,
  execution, and runtime integrations
- `backend/app/rag/` — ingestion, retrieval, and vector storage
- `backend/app/routers/` — public API and authenticated admin API
- `backend/alembic/` — database migrations
- `frontend/src/` — React application and admin/chat interfaces
- `helm/agentic-guard-demo/` — Kubernetes Helm chart

## Documentation

- [AGENTIC.md](AGENTIC.md) — architecture, security checkpoints, and demo
  walkthrough
- [RAG_DESIGN.md](RAG_DESIGN.md) — retrieval behavior, relevance filtering,
  and known limitations
- [frontend/README.md](frontend/README.md) — frontend-specific development
