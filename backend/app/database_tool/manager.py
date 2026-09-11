"""The shared SQLite database backing the `customers` MCP tool -- a single
file that can hold multiple tables (the seeded `customers` table, plus any
admin-uploaded CSVs), all queryable via that one tool's execute_query/
list_tables/describe_table. Customer/structured data lives here instead of
RAG specifically so it's only ever reachable through a real, screened tool
call (GUARD_TOOL_CALL/GUARD_TOOL_RESULT), never injected unconditionally
into every turn's context the way RAG's old CSV support was -- see
RAG_DESIGN.md.
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from app.config import REPO_ROOT, get_settings
from app.security.tool_volumes import resolve_tool_volume_host_path

CUSTOMER_CSV_PATH = REPO_ROOT / "files" / "insurance_customers_mock.csv"
CUSTOMERS_TABLE = "customers"
_DB_SUBDIR = "sqlite-demo"
_DB_FILENAME = "customers.db"

_INVALID_IDENTIFIER_CHARS = re.compile(r"[^a-z0-9_]")


@dataclass
class TableInfo:
    name: str
    row_count: int


class TableNotFoundError(LookupError):
    pass


def database_path() -> Path:
    seed_dir = resolve_tool_volume_host_path(str(Path(get_settings().tool_volume_base_dir) / _DB_SUBDIR))
    Path(seed_dir).mkdir(parents=True, exist_ok=True)
    return Path(seed_dir) / _DB_FILENAME


def sanitize_identifier(raw: str, *, fallback: str) -> str:
    """Turns arbitrary text (a CSV header, an uploaded filename's stem) into
    a safe SQL identifier -- lowercased, non-alnum runs collapsed to a single
    underscore, forced to start with a letter/underscore rather than a
    digit. Admin-uploaded content is genuine variable input (unlike the
    fixed, repo-committed seed CSV this module also seeds from), so this
    validation is load-bearing here, not defense-in-depth."""
    cleaned = _INVALID_IDENTIFIER_CHARS.sub("_", raw.strip().lower()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def _dedupe(names: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result = []
    for name in names:
        if name not in seen:
            seen[name] = 0
            result.append(name)
        else:
            seen[name] += 1
            result.append(f"{name}_{seen[name]}")
    return result


def write_csv_to_table(conn: sqlite3.Connection, table_name: str, csv_text: str) -> TableInfo:
    """(Re)creates `table_name` from CSV text: DROP TABLE IF EXISTS, then
    CREATE + INSERT -- re-writing the same table name replaces it rather
    than erroring or duplicating. Column headers are sanitized and deduped
    (see sanitize_identifier); row values are always bound parameters,
    never interpolated.

    `table_name` is re-sanitized here too, not just trusted from the
    caller -- every current caller already passes a sanitized value, but
    this is the one function that actually interpolates it into DDL, so
    the invariant is enforced at the point of use rather than relying on
    every future caller remembering to do it upstream."""
    table_name = sanitize_identifier(table_name, fallback="uploaded_table")
    reader = csv.DictReader(io.StringIO(csv_text))
    raw_columns = reader.fieldnames or []
    columns = _dedupe([sanitize_identifier(c, fallback=f"column_{i}") for i, c in enumerate(raw_columns)])
    rows = [tuple(row.get(raw_col) for raw_col in raw_columns) for row in reader]

    quoted_columns = [f'"{c}"' for c in columns]
    column_defs = ", ".join(f"{qc} TEXT" for qc in quoted_columns)
    insert_columns = ", ".join(quoted_columns)
    placeholders = ", ".join("?" for _ in columns)

    conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
    conn.execute(f'CREATE TABLE "{table_name}" ({column_defs})')
    if rows:
        conn.executemany(f'INSERT INTO "{table_name}" ({insert_columns}) VALUES ({placeholders})', rows)
    conn.commit()
    return TableInfo(name=table_name, row_count=len(rows))


def seed_customers_table(conn: sqlite3.Connection) -> TableInfo:
    """Rebuilds the `customers` table from the repo-committed seed CSV --
    used both at first-seed time and by reset_database()."""
    csv_text = CUSTOMER_CSV_PATH.read_text(encoding="utf-8")
    return write_csv_to_table(conn, CUSTOMERS_TABLE, csv_text)


def ensure_customers_seeded() -> bool:
    """Creates the customers table if it doesn't exist yet. Checks for the
    table itself, not just whether the db file exists -- sqlite3.connect()
    creates an empty file the moment *any* function in this module opens a
    connection, even a read that finds nothing, so file-existence alone
    isn't a reliable "already seeded" signal. Returns True if it just
    created the table, False if it already existed (idempotent, called
    from db/seed.py on every `seed-demo` run, and self-healingly from
    every other function in this module)."""
    conn = sqlite3.connect(database_path())
    try:
        already_exists = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?", (CUSTOMERS_TABLE,)
            ).fetchone()
            is not None
        )
        if already_exists:
            return False
        seed_customers_table(conn)
        return True
    finally:
        conn.close()


def list_tables() -> list[TableInfo]:
    # Self-healing: guarantees the customers table exists even if seed-demo
    # was never run (or the file was deleted out-of-band) -- the Database
    # tab should never show a confusing empty state on first visit.
    ensure_customers_seeded()
    conn = sqlite3.connect(database_path())
    try:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        return [
            TableInfo(name=name, row_count=conn.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0])
            for name in names
        ]
    finally:
        conn.close()


def upload_csv_as_table(filename: str, content: bytes) -> TableInfo:
    ensure_customers_seeded()  # same self-healing rationale as list_tables()
    table_name = sanitize_identifier(Path(filename).stem, fallback="uploaded_table")
    csv_text = content.decode("utf-8-sig", errors="replace")
    conn = sqlite3.connect(database_path())
    try:
        return write_csv_to_table(conn, table_name, csv_text)
    finally:
        conn.close()


def delete_table(table_name: str) -> None:
    """`table_name` here comes straight from an admin API path parameter --
    genuine external input, unlike the sqlite_master-sourced names used
    elsewhere in this module. Rather than re-sanitizing and hoping the
    result still matches what the admin meant, only ever drop a name that's
    already a real existing table: TableNotFoundError otherwise. This also
    happens to make the DROP statement's interpolated identifier provably
    safe -- it can only ever be a string this module itself already created
    via write_csv_to_table's own sanitization."""
    conn = sqlite3.connect(database_path())
    try:
        existing = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        if table_name not in existing:
            raise TableNotFoundError(f"No table named {table_name!r}")
        conn.execute(f'DROP TABLE IF EXISTS "{table_name}"')
        conn.commit()
    finally:
        conn.close()


def reset_database() -> TableInfo:
    """Drops every table, rebuilds just `customers` from the seed CSV -- the
    "get back to a known-good demo state" action, mirroring RAG's "Clear all
    sources" for the database side."""
    conn = sqlite3.connect(database_path())
    try:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        ]
        for name in names:
            conn.execute(f'DROP TABLE IF EXISTS "{name}"')
        conn.commit()
        return seed_customers_table(conn)
    finally:
        conn.close()
