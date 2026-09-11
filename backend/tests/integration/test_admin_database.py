"""Covers the /api/admin/database/* endpoints -- separate from RAG on
purpose, since this data is only reachable via a screened tool call, never
injected into context. See app/database_tool/manager.py."""

from __future__ import annotations


def _patch_base_dir(monkeypatch, tmp_path):
    from app import config as config_module

    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "tool_volume_base_dir", str(tmp_path))


def test_requires_admin_auth(app_and_client):
    _, client, _ = app_and_client
    assert client.get("/api/admin/database/tables").status_code == 401
    assert client.post("/api/admin/database/reset").status_code == 401
    assert client.delete("/api/admin/database/tables/customers").status_code == 401


def test_list_tables_shows_the_seeded_customers_table(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    resp = admin_client.get("/api/admin/database/tables")

    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    assert body[0]["name"] == "customers"
    assert body[0]["row_count"] == 100


def test_upload_csv_creates_a_new_table(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    resp = admin_client.post(
        "/api/admin/database/upload-csv",
        files={"file": ("Products.csv", b"name,price\nWidget,9.99\n", "text/csv")},
    )

    assert resp.status_code == 200
    assert resp.json() == {"name": "products", "row_count": 1}
    names = {t["name"] for t in admin_client.get("/api/admin/database/tables").json()}
    assert names == {"customers", "products"}


def test_upload_rejects_non_csv(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    resp = admin_client.post(
        "/api/admin/database/upload-csv",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )

    assert resp.status_code == 400


def test_delete_table_removes_it(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    admin_client.post(
        "/api/admin/database/upload-csv",
        files={"file": ("extra.csv", b"a\n1\n", "text/csv")},
    )

    resp = admin_client.delete("/api/admin/database/tables/extra")

    assert resp.status_code == 200
    names = {t["name"] for t in admin_client.get("/api/admin/database/tables").json()}
    assert names == {"customers"}


def test_delete_nonexistent_table_returns_404(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    resp = admin_client.delete("/api/admin/database/tables/does_not_exist")

    assert resp.status_code == 404


def test_delete_table_rejects_sql_injection_attempt(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    resp = admin_client.delete("/api/admin/database/tables/%27%3B%20DROP%20TABLE%20customers%3B%20--")

    assert resp.status_code == 404
    names = {t["name"] for t in admin_client.get("/api/admin/database/tables").json()}
    assert names == {"customers"}  # customers table must survive untouched


def test_reset_drops_extra_tables_and_restores_customers(admin_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    admin_client.post(
        "/api/admin/database/upload-csv",
        files={"file": ("extra.csv", b"a\n1\n", "text/csv")},
    )

    resp = admin_client.post("/api/admin/database/reset")

    assert resp.status_code == 200
    assert resp.json() == {"name": "customers", "row_count": 100}
    names = {t["name"] for t in admin_client.get("/api/admin/database/tables").json()}
    assert names == {"customers"}
