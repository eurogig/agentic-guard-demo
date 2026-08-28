from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import cli
from app.db.base import Base
from app.db.models.auth import AdminUser
from app.security.auth import hash_password, verify_password


@pytest.fixture()
def cli_db(tmp_path, monkeypatch):
    """Points app.cli's module-level SessionLocal at a throwaway sqlite
    file instead of the real default DB -- cli.py binds SessionLocal and
    run_migrations as local names at import time, so patching them on the
    `cli` module (not app.db.base) is what actually takes effect."""
    from app.db import models as _models  # noqa: F401 — registers every model on Base.metadata

    engine = create_engine(f"sqlite:///{tmp_path / 'cli-test.db'}", connect_args={"check_same_thread": False})
    TestSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(cli, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(cli, "run_migrations", lambda: None)
    monkeypatch.setenv("ADMIN_SETUP_TOKEN", "correct-token")
    return TestSessionLocal


def _seed_admin(cli_db, username="admin", password="old-password-123"):
    db = cli_db()
    db.add(AdminUser(username=username, password_hash=hash_password(password)))
    db.commit()
    db.close()


def test_reset_password_rejects_wrong_setup_token(cli_db, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "irrelevant")
    assert cli.reset_password("admin", "wrong-token") == 1


def test_reset_password_rejects_unknown_username(cli_db, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt="": "irrelevant")
    assert cli.reset_password("nobody", "correct-token") == 1


def test_reset_password_updates_hash_for_existing_user(cli_db, monkeypatch):
    _seed_admin(cli_db)
    prompts = iter(["new-password-456", "new-password-456"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(prompts))

    assert cli.reset_password("admin", "correct-token") == 0

    db = cli_db()
    user = db.query(AdminUser).filter_by(username="admin").one()
    assert verify_password("new-password-456", user.password_hash)
    assert not verify_password("old-password-123", user.password_hash)
    db.close()


def test_reset_password_rejects_mismatched_confirmation_and_leaves_hash_unchanged(cli_db, monkeypatch):
    _seed_admin(cli_db)
    prompts = iter(["new-password-456", "different-789"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(prompts))

    assert cli.reset_password("admin", "correct-token") == 1

    db = cli_db()
    user = db.query(AdminUser).filter_by(username="admin").one()
    assert verify_password("old-password-123", user.password_hash)
    db.close()


def test_create_admin_still_works_after_the_shared_helper_refactor(cli_db, monkeypatch):
    prompts = iter(["fresh-password-789", "fresh-password-789"])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(prompts))

    assert cli.create_admin("admin", "correct-token") == 0

    db = cli_db()
    user = db.query(AdminUser).filter_by(username="admin").one()
    assert verify_password("fresh-password-789", user.password_hash)
    db.close()
