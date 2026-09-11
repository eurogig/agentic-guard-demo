from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.logging_config import configure_logging
from app.routers import (
    admin_auth,
    admin_config,
    admin_database,
    admin_prompts,
    admin_rag,
    admin_tools,
    admin_transfer,
    public_chat,
)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.data_dir)
    app = FastAPI(title="Agentic Guard Demo", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(public_chat.router)
    app.include_router(admin_auth.router)
    app.include_router(admin_config.router)
    app.include_router(admin_rag.router)
    app.include_router(admin_database.router)
    app.include_router(admin_tools.router)
    app.include_router(admin_prompts.router)
    app.include_router(admin_transfer.router)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    return app


app = create_app()
