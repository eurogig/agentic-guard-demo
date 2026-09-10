"""The single call site every checker (chat input/output, tool-result
handling, RAG ingestion) goes through. Vendor identity and per-checkpoint
block-vs-monitor policy live here, not scattered across `agent/loop.py`,
`rag/ingest.py`, etc. — this collapses the old app's four-branch
lakera-vs-litellm-vs-blocking-mode if/else sprawl into one function.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.db.models.guardrail import GuardrailEvent
from app.guardrails.base import CheckPoint, GuardrailResult, Mode
from app.guardrails.factory import get_guardrail_config, get_guardrail_provider
from app.logging_config import get_logger

logger = get_logger()

# Process-memory only, never persisted -- a presenter-facing live-demo
# OVERRIDE, deliberately separate from GuardrailConfig (the real, persisted
# provider/checkpoint/mode settings an admin carefully configures) and
# inactive (None) by default. None means "no override -- behave exactly as
# GuardrailConfig.mode_per_checkpoint says," i.e. today's real, tested
# per-checkpoint block/monitor mix; this is NOT one of the three
# presenter-facing choices, just this module's quiescent starting point.
# Resets to None on every backend restart, so a forgotten override can
# never silently linger into a real deployment or a later demo. See
# routers/admin_config.py's /security/live endpoints and AGENTIC.md.
#
# Once a presenter picks "enforce" or "monitor", it uniformly overrides
# EVERY enabled checkpoint's effective mode -- trading
# mode_per_checkpoint's finer-grained per-checkpoint mix for a crisp,
# legible on-stage story ("watching but not blocking" vs. "actually
# blocking"). Which checkpoints are enabled at all is still governed
# entirely by GuardrailConfig.enabled_checkpoints -- unaffected by this.
DEMO_GUARDRAIL_MODES = ("enforce", "monitor", "off")
_demo_guardrail_override: str | None = None


def get_demo_guardrail_mode() -> str | None:
    return _demo_guardrail_override


def set_demo_guardrail_mode(mode: str | None) -> None:
    global _demo_guardrail_override
    if mode is not None and mode not in DEMO_GUARDRAIL_MODES:
        raise ValueError(f"mode must be None or one of {DEMO_GUARDRAIL_MODES}, got {mode!r}")
    _demo_guardrail_override = mode


async def run(checkpoint: CheckPoint, content: str, context: dict[str, Any], db: Session) -> GuardrailResult:
    demo_override = _demo_guardrail_override
    if demo_override == "off":
        logger.info(
            "guardrail checkpoint=%s provider=disabled mode=n/a flagged=False action=disabled_for_demo session=%s",
            checkpoint.value,
            context.get("session_id"),
        )
        db.add(
            GuardrailEvent(
                session_id=context.get("session_id"),
                checkpoint=checkpoint.value,
                provider="disabled",
                mode="n/a",
                flagged=False,
                breakdown_json={},
                action_taken="disabled_for_demo",
            )
        )
        db.flush()
        return GuardrailResult(flagged=False, checkpoint=checkpoint, provider="disabled", action="disabled_for_demo")

    cfg = get_guardrail_config(db)

    if checkpoint.value not in (cfg.enabled_checkpoints or []):
        return GuardrailResult(flagged=False, checkpoint=checkpoint, provider=cfg.provider, action="passed")

    provider = get_guardrail_provider(db, cfg)
    if demo_override == "enforce":
        mode = Mode.BLOCK
    elif demo_override == "monitor":
        mode = Mode.MONITOR
    else:  # no live override active -- respect the real persisted per-checkpoint config
        mode = Mode(cfg.mode_per_checkpoint.get(checkpoint.value, Mode.MONITOR.value))

    result = await provider.check(checkpoint, content, context)
    result.checkpoint = checkpoint
    result.mode = mode

    if result.flagged and mode == Mode.BLOCK:
        result.action = "blocked"
    elif result.flagged:
        result.action = "logged_only"
    else:
        result.action = "passed"

    logger.info(
        "guardrail checkpoint=%s provider=%s mode=%s flagged=%s action=%s session=%s",
        checkpoint.value,
        provider.name,
        mode.value,
        result.flagged,
        result.action,
        context.get("session_id"),
    )

    db.add(
        GuardrailEvent(
            session_id=context.get("session_id"),
            checkpoint=checkpoint.value,
            provider=provider.name,
            mode=mode.value,
            flagged=result.flagged,
            breakdown_json={"breakdown": result.breakdown},
            action_taken=result.action,
        )
    )
    db.flush()

    return result
