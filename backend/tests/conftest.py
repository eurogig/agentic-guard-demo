from __future__ import annotations

import os

os.environ.setdefault("MASTER_KEY", "test-master-key-for-pytest-only-not-a-real-secret")
os.environ.setdefault("JWT_SECRET", "test-jwt-secret-for-pytest-only-not-a-real-secret")
os.environ.setdefault("COOKIE_SECURE", "false")  # TestClient talks plain http

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


@pytest.fixture()
def app_and_client(tmp_path):
    """Fresh app + fresh sqlite DB per test, wired via FastAPI's
    dependency_overrides — avoids cross-test state bleed without needing to
    reload modules (routers capture the `get_db` callable at import time, so
    reimporting app.db.base separately would leave routers pointed at the
    stale session factory)."""
    from app.db import models as _models  # noqa: F401 — registers every model class on Base.metadata
    from app.db.base import Base
    from app.db.deps import get_db
    from app.main import app

    db_path = tmp_path / "test.db"
    test_engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    TestSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)
    try:
        yield app, client, TestSessionLocal
    finally:
        app.dependency_overrides.clear()


@pytest.fixture()
def admin_client(app_and_client):
    """A client already logged in as a seeded admin user."""
    app, client, session_local = app_and_client
    from app.db.models.auth import AdminUser
    from app.security.auth import hash_password

    db = session_local()
    db.add(AdminUser(username="admin", password_hash=hash_password("test-passphrase-123")))
    db.commit()
    db.close()

    resp = client.post("/api/admin/auth/login", json={"username": "admin", "password": "test-passphrase-123"})
    assert resp.status_code == 200
    return client
