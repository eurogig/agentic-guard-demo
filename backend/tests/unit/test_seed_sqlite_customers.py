from __future__ import annotations

import sqlite3

from app.db.models.tools import ToolServer
from app.db.seed import seed_customer_database_tool


def _patch_base_dir(monkeypatch, tmp_path):
    from app import config as config_module

    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "tool_volume_base_dir", str(tmp_path))


def test_seeds_customers_tool_and_sqlite_file_on_empty_table(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    inserted = seed_customer_database_tool(db)

    assert inserted == 1
    server = db.query(ToolServer).filter_by(name="customers").one()
    assert server.runtime_backend == "toolhive"
    assert server.launch_spec_json["image"] == "ghcr.io/stackloklabs/sqlite-mcp/server:0.1.0"
    assert server.launch_spec_json["args"] == ["-db", "/data/customers.db"]
    assert "-read-write" not in server.launch_spec_json["args"], "must default to read-only"
    assert server.launch_spec_json["volumes"], "customers tool must have its seed db mounted"
    db.close()


def test_seeding_twice_does_not_duplicate(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    seed_customer_database_tool(db)
    second_run_inserted = seed_customer_database_tool(db)

    assert second_run_inserted == 0
    assert db.query(ToolServer).filter_by(name="customers").count() == 1
    db.close()


def test_sqlite_file_has_expected_rows_and_columns(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    seed_customer_database_tool(db)

    db_path = tmp_path / "sqlite-demo" / "customers.db"
    assert db_path.exists()
    conn = sqlite3.connect(db_path)
    try:
        cols = [row[1] for row in conn.execute("PRAGMA table_info(customers)").fetchall()]
        assert "credit_card_number" in cols
        assert "first_name" in cols
        count = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
        assert count == 100
        melissa = conn.execute("SELECT last_name FROM customers WHERE first_name = 'Melissa'").fetchone()
        assert melissa == ("Williams",)
    finally:
        conn.close()
    db.close()
