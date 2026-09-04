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


async def run(checkpoint: CheckPoint, content: str, context: dict[str, Any], db: Session) -> GuardrailResult:
    cfg = get_guardrail_config(db)

    if checkpoint.value not in (cfg.enabled_checkpoints or []):
        return GuardrailResult(flagged=False, checkpoint=checkpoint, provider=cfg.provider, action="passed")

    provider = get_guardrail_provider(db, cfg)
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
