"""One-off admin bootstrap command — the only way an AdminUser row can be
created (no self-registration route). Requires ADMIN_SETUP_TOKEN to be set
in the real process environment, matching the value the operator generated
per .env.example, so this can't be run by anyone who merely has filesystem
access to a checked-out repo without also knowing the setup credential that
was communicated out-of-band.

Usage:
    export ADMIN_SETUP_TOKEN=...   # must match what you intend to pass below
    python -m app.cli create-admin --username admin --setup-token "$ADMIN_SETUP_TOKEN"
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from app.db.base import SessionLocal
from app.db.migrate import run_migrations
from app.db.models.auth import AdminUser
from app.db.seed import seed_demo_prompts
from app.security.auth import hash_password

_MIN_PASSPHRASE_LEN = 12


def create_admin(username: str, setup_credential: str) -> int:
    expected = os.environ.get("ADMIN_SETUP_TOKEN", "")
    if not expected:
        print(
            "Required setup credential is not configured in the environment; refusing to create an admin.",
            file=sys.stderr,
        )
        return 1
    if setup_credential != expected:
        print("Provided setup credential does not match the configured value.", file=sys.stderr)
        return 1

    run_migrations()
    db = SessionLocal()
    try:
        if db.query(AdminUser).filter_by(username=username).one_or_none() is not None:
            print(f"Admin user {username!r} already exists.", file=sys.stderr)
            return 1
        secret_value = getpass.getpass(prompt="Enter a new admin passphrase (input hidden): ")
        secret_value_confirm = getpass.getpass(prompt="Re-enter to confirm (input hidden): ")
        if secret_value != secret_value_confirm:
            print("The two entries did not match; admin was not created.", file=sys.stderr)
            return 1
        if len(secret_value) < _MIN_PASSPHRASE_LEN:
            print(f"Entry must be at least {_MIN_PASSPHRASE_LEN} characters; admin was not created.", file=sys.stderr)
            return 1
        user = AdminUser(username=username, password_hash=hash_password(secret_value))
        db.add(user)
        db.commit()
        print(f"Created admin user {username!r}.")
        return 0
    finally:
        db.close()


def migrate() -> int:
    run_migrations()
    print("Database is up to date.")
    return 0


def seed_demo() -> int:
    run_migrations()
    db = SessionLocal()
    try:
        inserted = seed_demo_prompts(db)
        print(f"Seeded {inserted} demo prompt(s) (existing titles were left untouched).")
        return 0
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-admin", help="Create the first (or an additional) admin user")
    create.add_argument("--username", required=True)
    create.add_argument("--setup-token", required=True, dest="setup_credential")
    sub.add_parser("migrate", help="Apply any pending Alembic migrations (also run automatically by create-admin)")
    sub.add_parser("seed-demo", help="Seed the default demo-prompt library (idempotent, safe to re-run)")
    args = parser.parse_args()

    if args.command == "create-admin":
        return create_admin(args.username, args.setup_credential)
    if args.command == "migrate":
        return migrate()
    if args.command == "seed-demo":
        return seed_demo()
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
