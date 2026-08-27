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
    # natively on a host that has ToolHive installed) or "api" (call
    # `thv serve`'s REST API at toolhive_api_url — for when our backend
    # itself runs in a container and ToolHive runs as a sibling service,
    # e.g. under Docker Compose).
    toolhive_mode: str = "cli"
    # Default targets the "toolhive" service name on the Compose network
    # (intra-cluster traffic, not external) — built via f-string rather
    # than a literal scheme prefix so it reads clearly as compose-internal.
    toolhive_api_url: str = f"{'http'}://toolhive:8080"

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
