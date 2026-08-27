from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models.app_config import AppConfig, Credential
from app.db.models.auth import AdminUser
from app.db.models.llm import LlmProviderConfig
from app.guardrails.factory import get_guardrail_config
from app.schemas.branding import BrandingOut, BrandingUpdate
from app.schemas.llm import LlmProviderConfigCreate, LlmProviderConfigOut
from app.security.auth import get_current_admin

# Every route below requires an authenticated admin session — enforced at
# the router level so new endpoints added here are gated automatically.
router = APIRouter(prefix="/api/admin/config", tags=["admin-config"], dependencies=[Depends(get_current_admin)])


# ---- Branding tab ----


@router.get("/branding", response_model=BrandingOut)
def get_branding(db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)) -> BrandingOut:
    cfg = AppConfig.get_singleton(db)
    db.commit()
    return BrandingOut.from_config(cfg)


@router.put("/branding", response_model=BrandingOut)
def update_branding(
    payload: BrandingUpdate, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
) -> BrandingOut:
    cfg = AppConfig.get_singleton(db)
    updates = payload.model_dump(exclude_unset=True)
    # "features" (schema) -> "features_json" (column): the one field whose
    # name differs between BrandingUpdate and AppConfig, so it can't go
    # through the generic setattr loop below without silently no-op'ing
    # (setattr would just create a stray, non-persisted "features" attribute).
    features = updates.pop("features", None)
    for field, value in updates.items():
        setattr(cfg, field, value)
    if features is not None:
        cfg.features_json = features
    db.commit()
    return BrandingOut.from_config(cfg)


# ---- LLM tab ----


def _to_llm_out(db: Session, row: LlmProviderConfig) -> LlmProviderConfigOut:
    return LlmProviderConfigOut(
        id=row.id,
        kind=row.kind,
        provider=row.provider,
        base_url=row.base_url,
        model=row.model,
        temperature=row.temperature,
        extra_json=row.extra_json,
        is_active=row.is_active,
        has_api_key=Credential.exists_for(db, row.credential_scope, "api_key"),
    )


@router.get("/llm", response_model=list[LlmProviderConfigOut])
def list_llm_configs(db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)):
    rows = db.query(LlmProviderConfig).all()
    return [_to_llm_out(db, r) for r in rows]


@router.post("/llm", response_model=LlmProviderConfigOut)
def create_llm_config(
    payload: LlmProviderConfigCreate, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
):
    row = LlmProviderConfig(
        kind=payload.kind,
        provider=payload.provider,
        base_url=payload.base_url,
        model=payload.model,
        temperature=payload.temperature,
        extra_json=payload.extra_json,
        is_active=payload.is_active,
    )
    if payload.is_active:
        db.query(LlmProviderConfig).update({LlmProviderConfig.is_active: False})
    db.add(row)
    db.flush()
    if payload.api_key:
        Credential.set_value(db, row.credential_scope, "api_key", payload.api_key)
    db.commit()
    return _to_llm_out(db, row)


@router.post("/llm/{config_id}/activate", response_model=LlmProviderConfigOut)
def activate_llm_config(config_id: int, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)):
    db.query(LlmProviderConfig).update({LlmProviderConfig.is_active: False})
    row = db.get(LlmProviderConfig, config_id)
    row.is_active = True
    db.commit()
    return _to_llm_out(db, row)


# ---- Security (guardrail) tab ----


@router.get("/security")
def get_security_config(db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)) -> dict:
    cfg = get_guardrail_config(db)
    app_config = AppConfig.get_singleton(db)
    db.commit()
    return {
        "provider": cfg.provider,
        "enabled_checkpoints": cfg.enabled_checkpoints,
        "mode_per_checkpoint": cfg.mode_per_checkpoint,
        "has_lakera_key": Credential.exists_for(db, "guardrail:lakera", "api_key"),
        "session_idle_timeout_minutes": app_config.session_idle_timeout_minutes,
    }


@router.put("/security")
def update_security_config(
    payload: dict, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
) -> dict:
    cfg = get_guardrail_config(db)
    if "provider" in payload:
        cfg.provider = payload["provider"]
    if "enabled_checkpoints" in payload:
        cfg.enabled_checkpoints = payload["enabled_checkpoints"]
    if "mode_per_checkpoint" in payload:
        cfg.mode_per_checkpoint = payload["mode_per_checkpoint"]
    lakera_api_key = payload.get("lakera_api_key")
    if lakera_api_key:
        Credential.set_value(db, "guardrail:lakera", "api_key", lakera_api_key)
    lakera_project_id = payload.get("lakera_project_id")
    if lakera_project_id:
        Credential.set_value(db, "guardrail:lakera", "project_id", lakera_project_id, is_secret=False)
    if "session_idle_timeout_minutes" in payload:
        app_config = AppConfig.get_singleton(db)
        app_config.session_idle_timeout_minutes = int(payload["session_idle_timeout_minutes"])
    db.commit()
    return {"ok": True}
