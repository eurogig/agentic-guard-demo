from __future__ import annotations

from sqlalchemy.orm import Session

from app.db.models.app_config import Credential
from app.db.models.guardrail import GuardrailConfig
from app.guardrails.base import GuardrailProvider
from app.guardrails.noop_provider import NoopProvider


def get_guardrail_config(db: Session) -> GuardrailConfig:
    cfg = db.get(GuardrailConfig, 1)
    if cfg is None:
        cfg = GuardrailConfig(id=1)
        db.add(cfg)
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
