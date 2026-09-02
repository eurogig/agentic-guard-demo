"""get_guardrail_config()'s self-healing backfill: an install that predates
a checkpoint added later (tool_call/tool_definition) must pick it up
without a data migration, or that checkpoint silently never fires
(guardrail_service.run() short-circuits on checkpoint not in
enabled_checkpoints)."""

from __future__ import annotations

from app.db.models.guardrail import GuardrailConfig
from app.guardrails.factory import get_guardrail_config


def test_backfills_checkpoints_missing_from_a_pre_existing_row(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()

    # Simulate a row created before tool_call/tool_definition existed --
    # only the original four checkpoints, exactly as an old install's
    # stored JSON would look.
    db.add(
        GuardrailConfig(
            id=1,
            provider="none",
            enabled_checkpoints=["input", "output", "tool_result", "rag_ingestion"],
            mode_per_checkpoint={
                "input": "block",
                "output": "block",
                "tool_result": "monitor",
                "rag_ingestion": "monitor",
            },
        )
    )
    db.commit()

    cfg = get_guardrail_config(db)

    assert "tool_call" in cfg.enabled_checkpoints
    assert "tool_definition" in cfg.enabled_checkpoints
    assert cfg.mode_per_checkpoint["tool_call"] == "monitor"
    assert cfg.mode_per_checkpoint["tool_definition"] == "monitor"
    # Pre-existing keys/values must survive the backfill untouched.
    assert cfg.mode_per_checkpoint["input"] == "block"
    db.close()


def test_does_not_touch_a_row_that_already_has_every_checkpoint(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()

    cfg = get_guardrail_config(db)  # fresh row, already has every default checkpoint
    before_enabled = list(cfg.enabled_checkpoints)
    before_modes = dict(cfg.mode_per_checkpoint)

    cfg_again = get_guardrail_config(db)

    assert cfg_again.enabled_checkpoints == before_enabled
    assert cfg_again.mode_per_checkpoint == before_modes
    db.close()
