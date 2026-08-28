from __future__ import annotations

import sqlite3

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    pass


@event.listens_for(Engine, "connect")
def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record) -> None:
    # SQLite does not enforce FOREIGN KEY constraints (including
    # ondelete=CASCADE/SET NULL) unless this pragma is set on every single
    # connection -- without it, e.g. deleting a session silently leaves its
    # messages/tool_call_traces behind instead of cascading, and deleting an
    # llm_provider_config silently leaves stale demo_prompts pointing at a
    # now-nonexistent id instead of nulling them. No-op for non-sqlite3
    # DBAPI connections (e.g. psycopg for Postgres, which enforces FKs by
    # default already). Listening on the Engine CLASS (not one instance)
    # so this applies process-wide, including engines created separately
    # from this module's own (e.g. the test suite's fixture engine).
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def _make_engine():
    settings = get_settings()
    url = settings.sqlalchemy_database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=connect_args)


engine = _make_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
