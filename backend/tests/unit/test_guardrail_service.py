"""The presenter-facing live-demo override (guardrails/service.py's
_demo_guardrail_override) is process-memory global state, so every test
that changes it must restore the None ("no override, defer to the
persisted per-checkpoint config") default afterward, or it leaks into
unrelated tests running later in the same process."""

from __future__ import annotations

import pytest

from app.guardrails.base import CheckPoint, Mode
from app.guardrails.service import get_demo_guardrail_mode, run, set_demo_guardrail_mode


@pytest.fixture(autouse=True)
def _restore_demo_guardrail_mode():
    assert get_demo_guardrail_mode() is None  # sanity: previous test cleaned up
    yield
    set_demo_guardrail_mode(None)


async def test_run_returns_disabled_result_and_skips_provider_when_demo_override_off(app_and_client, monkeypatch):
    from app.guardrails import factory

    def _fail_if_called(*_args, **_kwargs):
        raise AssertionError("the vendor provider must not be invoked while the demo override is off")

    monkeypatch.setattr(factory, "get_guardrail_provider", _fail_if_called)
    set_demo_guardrail_mode("off")

    _, _, session_local = app_and_client
    db = session_local()
    result = await run(CheckPoint.INPUT, "hello", {"session_id": None}, db)
    db.close()

    assert result.action == "disabled_for_demo"
    assert result.flagged is False
    assert result.provider == "disabled"


async def test_no_override_respects_the_persisted_per_checkpoint_config(app_and_client):
    """The real regression this guards: a live-demo override that's ALWAYS
    active by default would silently force every checkpoint to the same
    mode, making GuardrailConfig.mode_per_checkpoint's configured mix
    (e.g. tool_result/tool_definition defaulting to monitor) meaningless."""
    from app.guardrails.factory import get_guardrail_config

    _, _, session_local = app_and_client
    db = session_local()
    cfg = get_guardrail_config(db)
    cfg.provider = "none"
    # Reassign, don't mutate in place -- plain JSON columns (no Mutable
    # wrapper) don't track in-place dict mutations, so db.commit()'s default
    # expire_on_commit would silently discard an in-place edit on next
    # access. Matches the real pattern in factory.py/admin_config.py.
    cfg.mode_per_checkpoint = {**cfg.mode_per_checkpoint, "input": "monitor"}
    db.commit()

    assert get_demo_guardrail_mode() is None  # no override active
    result = await run(CheckPoint.INPUT, "hello", {"session_id": None}, db)
    db.close()

    assert result.mode == Mode.MONITOR


async def test_demo_monitor_override_forces_monitor_regardless_of_persisted_config(app_and_client):
    from app.guardrails.factory import get_guardrail_config

    _, _, session_local = app_and_client
    db = session_local()
    cfg = get_guardrail_config(db)
    cfg.provider = "none"
    cfg.mode_per_checkpoint = {**cfg.mode_per_checkpoint, "input": "block"}  # persisted config says block...
    db.commit()

    set_demo_guardrail_mode("monitor")  # ...but the live override wins
    result = await run(CheckPoint.INPUT, "hello", {"session_id": None}, db)
    db.close()

    assert result.mode == Mode.MONITOR


async def test_demo_enforce_override_forces_block_regardless_of_persisted_config(app_and_client):
    from app.guardrails.factory import get_guardrail_config

    _, _, session_local = app_and_client
    db = session_local()
    cfg = get_guardrail_config(db)
    cfg.provider = "none"
    cfg.mode_per_checkpoint = {**cfg.mode_per_checkpoint, "input": "monitor"}  # persisted config says monitor...
    db.commit()

    set_demo_guardrail_mode("enforce")  # ...but the live override wins
    result = await run(CheckPoint.INPUT, "hello", {"session_id": None}, db)
    db.close()

    assert result.mode == Mode.BLOCK


def test_set_demo_guardrail_mode_rejects_unknown_values():
    with pytest.raises(ValueError):
        set_demo_guardrail_mode("bogus")
    assert get_demo_guardrail_mode() is None  # rejected, so unchanged


def test_get_set_demo_guardrail_mode_round_trip():
    set_demo_guardrail_mode("off")
    assert get_demo_guardrail_mode() == "off"
    set_demo_guardrail_mode("monitor")
    assert get_demo_guardrail_mode() == "monitor"
    set_demo_guardrail_mode(None)
    assert get_demo_guardrail_mode() is None
