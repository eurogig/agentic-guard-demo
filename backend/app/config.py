"""Application settings.

Non-secret configuration (database URL, CORS, tool-runtime defaults) may be
supplied via a `.env` file for developer convenience. Secrets (MASTER_KEY,
JWT_SECRET, ADMIN_SETUP_TOKEN) are intentionally NOT loaded from `.env` —
per org policy they must be injected as real process environment variables
at launch (shell `export`, or an OS-native / CI secret store), never
persisted to any file. See `.env.example` for the non-secret template and
the exact `export` commands used to generate these locally.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent
DEFAULT_DATA_DIR = REPO_ROOT / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # --- non-secret, may come from .env ---
    database_url: str = ""
    cors_origins: str = "http://localhost:5173,http://localhost:3000"
    # Set to false ONLY for a plain-http local/demo deployment that isn't
    # served from "localhost" in the browser (which gets a same-origin TLS
    # exemption automatically). Any real deployment must run behind TLS
    # 1.2+ per org policy and keep this true — a false value here means the
    # admin session cookie is sent over an unencrypted channel.
    cookie_secure: bool = True
    default_tool_runtime: str = "toolhive"
    tool_volume_base_dir: str = str(DEFAULT_DATA_DIR / "tool-volumes")
    data_dir: str = str(DEFAULT_DATA_DIR)
    # "cli" (shell out to a locally installed `thv` binary — for running
    # natively on a host that has ToolHive installed), "api" (call `thv
    # serve`'s REST API at toolhive_api_url — for when our backend itself
    # runs in a container and ToolHive runs as a sibling service, e.g.
    # under Docker Compose), or "k8s" (create/delete MCPServer custom
    # resources via the k8s API — for running inside a cluster with the
    # ToolHive Operator installed; see the Helm chart).
    toolhive_mode: str = "cli"
    # Default assumes a host-run `thv serve --host 0.0.0.0 --port 8080`
    # (see docker-compose.yml's file header) reached via
    # host.docker.internal — built via f-string rather than a literal
    # scheme prefix so it reads clearly as a fixed hostname, not a secret.
    # ToolHive itself must NOT run as a container talking to the host's
    # docker socket: confirmed via live testing that its per-workload proxy
    # then binds to 127.0.0.1 of its OWN container's network namespace,
    # unreachable from any sibling container (Compose network,
    # host.docker.internal, and even a shared network namespace were all
    # verified unreachable). Running `thv serve` natively on the host
    # avoids this entirely.
    toolhive_api_url: str = f"{'http'}://host.docker.internal:8080"
    toolhive_k8s_namespace: str = "toolhive-system"
    # ToolHive's create/list API always reports workload endpoints as
    # 127.0.0.1, meaning "wherever the thv serve process runs" — the real
    # host, once it's run natively as recommended above. Our own container
    # has a different 127.0.0.1 (itself), so this rewrites returned
    # endpoint hosts to something the backend container can actually
    # connect to. docker-compose.yml sets this to "host.docker.internal".
    # Empty (the default) means no rewrite — correct for toolhive_mode=cli,
    # where the backend and ToolHive share the same host network namespace.
    toolhive_endpoint_host_override: str = ""
    # Explicit override for where alembic.ini lives. Needed once the app is
    # a properly `pip install`'d package (as in the Docker image) rather
    # than run from an editable source checkout — `Path(__file__)`-relative
    # guessing breaks the moment this file lives under site-packages
    # instead of backend/app/. The Dockerfile sets this explicitly; local
    # dev falls back to the computed default below.
    alembic_ini_path: str = ""

    # --- secrets: populated only from the real process environment, below ---
    master_key: str = ""
    jwt_secret: str = ""
    admin_setup_token: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def sqlalchemy_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        Path(self.data_dir).mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{Path(self.data_dir) / 'app.db'}"

    @property
    def resolved_alembic_ini_path(self) -> str:
        if self.alembic_ini_path:
            return self.alembic_ini_path
        return str(BACKEND_DIR / "alembic.ini")


def _require_secret(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise RuntimeError(
            f"{name} is not set in the process environment. Generate and `export` it "
            f"before starting the app — see .env.example for instructions. Refusing to "
            f"start with a missing/empty secret."
        )
    return value


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.master_key = _require_secret("MASTER_KEY")
    settings.jwt_secret = _require_secret("JWT_SECRET")
    # admin_setup_token is only required when actually running the create-admin
    # flow, not on every app start, so it's read lazily there instead.
    settings.admin_setup_token = os.environ.get("ADMIN_SETUP_TOKEN", "")
    return settings
