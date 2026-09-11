from __future__ import annotations

import pytest

from app.database_tool import manager


def _patch_base_dir(monkeypatch, tmp_path):
    from app import config as config_module

    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "tool_volume_base_dir", str(tmp_path))


class TestSanitizeIdentifier:
    def test_lowercases_and_replaces_invalid_chars(self):
        assert manager.sanitize_identifier("First Name!", fallback="x") == "first_name"

    def test_replaces_each_invalid_char_and_strips_leading_trailing_underscores(self):
        assert manager.sanitize_identifier("--a-b--", fallback="x") == "a_b"

    def test_falls_back_when_empty_after_cleaning(self):
        assert manager.sanitize_identifier("!!!", fallback="fallback_name") == "fallback_name"

    def test_prefixes_when_starting_with_a_digit(self):
        assert manager.sanitize_identifier("123abc", fallback="x") == "t_123abc"


async def test_ensure_customers_seeded_creates_file_once(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)

    created_first = manager.ensure_customers_seeded()
    created_second = manager.ensure_customers_seeded()

    assert created_first is True
    assert created_second is False
    assert manager.database_path().exists()


async def test_list_tables_reflects_the_seeded_customers_table(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()

    tables = manager.list_tables()

    assert len(tables) == 1
    assert tables[0].name == "customers"
    assert tables[0].row_count == 100


async def test_upload_csv_as_table_creates_a_new_table(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()

    info = manager.upload_csv_as_table("Products Catalog.csv", b"name,price\nWidget,9.99\nGadget,19.99\n")

    assert info.name == "products_catalog"
    assert info.row_count == 2
    names = {t.name for t in manager.list_tables()}
    assert names == {"customers", "products_catalog"}


async def test_reuploading_the_same_filename_replaces_the_table(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()

    manager.upload_csv_as_table("catalog.csv", b"name\nfirst\n")
    info = manager.upload_csv_as_table("catalog.csv", b"name\nsecond\nthird\n")

    assert info.row_count == 2
    tables = [t for t in manager.list_tables() if t.name == "catalog"]
    assert len(tables) == 1
    assert tables[0].row_count == 2


async def test_delete_table_removes_it(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()
    manager.upload_csv_as_table("extra.csv", b"a\n1\n")

    manager.delete_table("extra")

    names = {t.name for t in manager.list_tables()}
    assert names == {"customers"}


async def test_delete_table_rejects_a_name_that_does_not_exist(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()

    with pytest.raises(manager.TableNotFoundError):
        manager.delete_table("'; DROP TABLE customers; --")


async def test_reset_database_drops_extra_tables_and_restores_customers(tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    manager.ensure_customers_seeded()
    manager.upload_csv_as_table("extra.csv", b"a\n1\n")
    manager.delete_table("customers")  # simulate an admin having deleted the seeded table too

    info = manager.reset_database()

    assert info.name == "customers"
    assert info.row_count == 100
    names = {t.name for t in manager.list_tables()}
    assert names == {"customers"}
