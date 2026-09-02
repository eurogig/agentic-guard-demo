from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models.app_config import Credential
from app.db.models.guardrail import DEFAULT_CHECKPOINTS, GuardrailConfig
from app.guardrails.base import GuardrailProvider, Mode
from app.guardrails.noop_provider import NoopProvider


def get_guardrail_config(db: Session) -> GuardrailConfig:
    cfg = db.get(GuardrailConfig, 1)
    if cfg is None:
        cfg = GuardrailConfig(id=1)
        db.add(cfg)
        db.flush()
        return cfg

    # Self-healing backfill for an install that predates a checkpoint added
    # later (e.g. tool_call/tool_definition) -- its enabled_checkpoints/
    # mode_per_checkpoint JSON was written once at row creation and never
    # retroactively updated, so without this a new checkpoint would silently
    # never fire on an existing install (guardrail_service.run() short-
    # circuits on `checkpoint.value not in enabled_checkpoints`). New keys
    # default to "monitor", never "block" -- never silently enforce
    # something an admin never configured.
    changed = False
    for cp in DEFAULT_CHECKPOINTS:
        if cp not in cfg.enabled_checkpoints:
            cfg.enabled_checkpoints = [*cfg.enabled_checkpoints, cp]
            changed = True
        if cp not in cfg.mode_per_checkpoint:
            cfg.mode_per_checkpoint = {**cfg.mode_per_checkpoint, cp: Mode.MONITOR.value}
            changed = True
    if changed:
        db.flush()
    return cfg


def get_guardrail_provider(db: Session, cfg: GuardrailConfig | None = None) -> GuardrailProvider:
    cfg = cfg or get_guardrail_config(db)
    if cfg.provider == "lakera":
        from app.guardrails.lakera_provider import LakeraProvider

        api_key = Credential.get_value(db, "guardrail:lakera", "api_key") or ""
        project_id = Credential.get_value(db, "guardrail:lakera", "project_id") or ""
        return LakeraProvider(api_key=api_key, project_id=project_id)
    return NoopProvider()
