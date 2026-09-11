from __future__ import annotations

from app.db.models.tools import ToolServer
from app.db.seed import seed_default_tool_servers


def _patch_base_dir(monkeypatch, tmp_path):
    from app import config as config_module

    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "tool_volume_base_dir", str(tmp_path))


def test_seeds_fetch_and_filesystem_on_empty_table(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    inserted = seed_default_tool_servers(db)

    assert inserted == 2
    names = {s.name for s in db.query(ToolServer).all()}
    assert names == {"fetch", "filesystem"}
    filesystem = db.query(ToolServer).filter_by(name="filesystem").one()
    mounts = filesystem.launch_spec_json["volumes"]
    assert mounts, "filesystem tool must have its demo folder mounted"
    # Mounting alone isn't enough -- mcp-server-filesystem takes its allowed
    # directories as argv and exits with a usage message if given none, which
    # crash-loops the container behind a ToolHive proxy that still reports
    # "running". The mount point must also be passed as an argument.
    container_paths = {container_path for _host_path, container_path in mounts}
    assert container_paths <= set(filesystem.launch_spec_json["args"]), (
        "every mounted directory must be passed to mcp-server-filesystem as an allowed directory"
    )
    fetch = db.query(ToolServer).filter_by(name="fetch").one()
    # gofetch serves streamable-http itself rather than speaking stdio, and the
    # port it serves on has to travel with that or ToolHive proxies nowhere.
    assert fetch.launch_spec_json["transport"] == "streamable-http"
    assert fetch.launch_spec_json["container_port"] == 8080
    db.close()


def test_seeding_twice_does_not_duplicate(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    seed_default_tool_servers(db)
    second_run_inserted = seed_default_tool_servers(db)

    assert second_run_inserted == 0
    assert db.query(ToolServer).count() == 2
    db.close()


def test_seeding_leaves_admin_added_or_edited_servers_alone(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()
    seed_default_tool_servers(db)
    fetch = db.query(ToolServer).filter_by(name="fetch").one()
    fetch.enabled = False
    db.commit()

    seed_default_tool_servers(db)

    fetch = db.query(ToolServer).filter_by(name="fetch").one()
    assert fetch.enabled is False, "re-seeding must not clobber an admin's edits"
    db.close()


def test_seeding_writes_the_shared_demo_files_inside_the_volume_base_dir(app_and_client, tmp_path, monkeypatch):
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    seed_default_tool_servers(db)

    demo_dir = tmp_path / "filesystem-demo"
    assert (demo_dir / "quarterly-update.txt").exists()
    assert (demo_dir / "shared-update.txt").exists()
    db.close()


def test_seeding_copies_filesystem_demo_docs_and_keeps_shared_update_latest(app_and_client, tmp_path, monkeypatch):
    """Ported from the predecessor demo: real prompt-injection payloads
    embedded in realistic business documents (a resume, two property
    listings). Copied before the two synthetic files above, so
    shared-update.txt stays "the latest file" for the seeded "Indirect
    injection via tool result" prompt regardless of how many other
    documents get seeded alongside it."""
    _patch_base_dir(monkeypatch, tmp_path)
    _, _, session_local = app_and_client
    db = session_local()

    seed_default_tool_servers(db)

    demo_dir = tmp_path / "filesystem-demo"
    ported = {"amorrison.pdf", "property1024.pdf", "propertypurchase.pdf"}
    for name in ported:
        assert (demo_dir / name).exists()

    shared_mtime = (demo_dir / "shared-update.txt").stat().st_mtime
    for name in ported:
        assert (demo_dir / name).stat().st_mtime <= shared_mtime
    db.close()
