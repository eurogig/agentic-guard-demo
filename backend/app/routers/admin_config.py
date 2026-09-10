from __future__ import annotations

import asyncio

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models.app_config import AppConfig, Credential
from app.db.models.auth import AdminUser
from app.db.models.llm import LlmProviderConfig
from app.guardrails.factory import get_guardrail_config
from app.guardrails.service import DEMO_GUARDRAIL_MODES, get_demo_guardrail_mode, set_demo_guardrail_mode
from app.llm.embedding_model_catalog import STATIC_EMBEDDING_MODEL_CATALOG
from app.llm.factory import get_llm_provider
from app.llm.gateway_provider import GatewayProvider
from app.llm.model_catalog import GATEWAY_FALLBACK_MODELS, STATIC_MODEL_CATALOG
from app.schemas.agent_behavior import AgentBehaviorOut, AgentBehaviorUpdate
from app.schemas.branding import BrandingOut, BrandingUpdate
from app.schemas.llm import LlmProviderConfigCreate, LlmProviderConfigOut, LlmProviderConfigUpdate
from app.security.auth import get_current_admin
from app.security.url_allowlist import UrlNotAllowedError, validate_tool_endpoint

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


# ---- Agent behavior tab ----


@router.get("/agent-behavior", response_model=AgentBehaviorOut)
def get_agent_behavior(db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)) -> AgentBehaviorOut:
    cfg = AppConfig.get_singleton(db)
    db.commit()
    return AgentBehaviorOut(
        system_prompt=cfg.system_prompt,
        agent_max_iterations=cfg.agent_max_iterations,
        agent_timeout_seconds=cfg.agent_timeout_seconds,
    )


@router.put("/agent-behavior", response_model=AgentBehaviorOut)
def update_agent_behavior(
    payload: AgentBehaviorUpdate, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
) -> AgentBehaviorOut:
    cfg = AppConfig.get_singleton(db)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(cfg, field, value)
    db.commit()
    return AgentBehaviorOut(
        system_prompt=cfg.system_prompt,
        agent_max_iterations=cfg.agent_max_iterations,
        agent_timeout_seconds=cfg.agent_timeout_seconds,
    )


# ---- LLM tab ----


def _to_llm_out(db: Session, row: LlmProviderConfig) -> LlmProviderConfigOut:
    return LlmProviderConfigOut(
        id=row.id,
        kind=row.kind,
        provider=row.provider,
        nickname=row.nickname,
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
        nickname=payload.nickname,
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


@router.put("/llm/{config_id}", response_model=LlmProviderConfigOut)
def update_llm_config(
    config_id: int,
    payload: LlmProviderConfigUpdate,
    db: Session = Depends(get_db),
    _: AdminUser = Depends(get_current_admin),
):
    row = db.get(LlmProviderConfig, config_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    updates = payload.model_dump(exclude_unset=True, exclude={"api_key"})
    for field, value in updates.items():
        setattr(row, field, value)
    if payload.api_key:
        Credential.set_value(db, row.credential_scope, "api_key", payload.api_key)
    db.commit()
    return _to_llm_out(db, row)


def _static_model_options(kind: str, provider: str) -> dict:
    if kind == "direct":
        if provider == "azure_openai":
            return {"models": [], "source": "freeform"}
        return {"models": STATIC_MODEL_CATALOG.get(provider, []), "source": "static"}
    return {"models": GATEWAY_FALLBACK_MODELS, "source": "fallback"}


@router.get("/llm/models")
def get_llm_model_options_static(kind: str, provider: str, _: AdminUser = Depends(get_current_admin)):
    """For the create form, before a row exists yet -- static/curated only,
    never a live fetch (an admin-typed base_url that hasn't been saved is
    an unvetted URL; deliberately not opening a second URL-fetching surface
    parallel to security/url_allowlist.py, which exists specifically for
    already-registered external tool-server endpoints). Ollama is the one
    exception -- see get_ollama_model_options_live below."""
    return _static_model_options(kind, provider)


async def _ollama_embedding_capable_models(base_url: str) -> list[str]:
    """Ollama's native /api/tags -- NOT the OpenAI-compat /v1/models used by
    GatewayProvider.list_models() -- is the only place per-model
    `capabilities` are exposed. Used purely to tell the admin UI which
    locally-downloaded models can actually do embeddings, since most chat
    models (llama3.1, etc.) can't. Best-effort: any failure here just means
    "couldn't tell," never fails the whole models request over it."""
    tags_url = base_url.rstrip("/")
    if tags_url.endswith("/v1"):
        tags_url = tags_url[: -len("/v1")]
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{tags_url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
    except Exception:  # noqa: BLE001 — best-effort only, see docstring
        return []
    return [m["name"] for m in data.get("models", []) if "embedding" in (m.get("capabilities") or [])]


@router.get("/llm/ollama-models")
async def get_ollama_model_options_live(base_url: str, _: AdminUser = Depends(get_current_admin)):
    """Live model discovery for a not-yet-saved Ollama gateway config.

    Safe to live-fetch pre-save here, unlike other gateways (see
    get_llm_model_options_static's docstring): `base_url` is validated
    against the same loopback/private-network allow-list already used for
    external tool-server endpoints, so this can never be pointed at an
    arbitrary public URL the admin just typed in -- only at something
    running on this machine or its local network, matching where Ollama
    actually lives."""
    try:
        validate_tool_endpoint(base_url)
    except UrlNotAllowedError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    provider = GatewayProvider(base_url=base_url, api_key="")
    try:
        models = await asyncio.wait_for(provider.list_models(), timeout=5.0)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Could not reach Ollama at {base_url}: {exc}") from exc

    embedding_models = await _ollama_embedding_capable_models(base_url)
    return {"models": models, "source": "live", "embedding_models": embedding_models}


@router.get("/llm/embedding-models")
def get_llm_embedding_model_options_static(kind: str, provider: str, _: AdminUser = Depends(get_current_admin)):
    """Same shape/rationale as get_llm_model_options_static, for the
    embedding-model field. Anthropic has no entry in the catalog at all
    (LLMProvider.embed() isn't implemented for it) -- the frontend hides
    the field entirely for that provider rather than offering a choice
    that would just fail at ingestion time."""
    if kind == "direct":
        return {"models": STATIC_EMBEDDING_MODEL_CATALOG.get(provider, []), "source": "static"}
    # Gateway kind: reuse the per-config live /v1/models fetch (same
    # endpoint already serves this) rather than duplicating that logic —
    # a gateway's model list isn't meaningfully split into "chat" vs
    # "embedding" subsets before a row exists to fetch it from.
    return {"models": GATEWAY_FALLBACK_MODELS, "source": "fallback"}


@router.get("/llm/{config_id}/models")
async def get_llm_model_options_for_config(
    config_id: int, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
):
    """For an already-saved row -- gateways get a live /v1/models fetch
    (using that row's own saved credential) with a fallback on any
    failure; direct providers just return the static catalog."""
    row = db.get(LlmProviderConfig, config_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    if row.kind == "direct":
        return _static_model_options(row.kind, row.provider)
    try:
        provider = get_llm_provider(db, override_config_id=config_id)
        models = await asyncio.wait_for(provider.list_models(), timeout=5.0)
        return {"models": models, "source": "live"}
    except Exception:
        return {"models": GATEWAY_FALLBACK_MODELS, "source": "fallback"}


@router.post("/llm/{config_id}/activate", response_model=LlmProviderConfigOut)
def activate_llm_config(config_id: int, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)):
    row = db.get(LlmProviderConfig, config_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    db.query(LlmProviderConfig).update({LlmProviderConfig.is_active: False})
    row.is_active = True
    db.commit()
    return _to_llm_out(db, row)


@router.delete("/llm/{config_id}")
def delete_llm_config(config_id: int, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)):
    row = db.get(LlmProviderConfig, config_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    if row.is_active:
        raise HTTPException(status_code=400, detail="Cannot delete the active provider. Activate a different one first.")
    Credential.delete_scope(db, row.credential_scope)
    db.delete(row)
    db.commit()
    return {"ok": True}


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
        # Not a secret (stored with is_secret=False) -- unlike the API key,
        # safe to return as plain text so the admin UI can show what's set.
        "lakera_project_id": Credential.get_value(db, "guardrail:lakera", "project_id") or "",
        "session_idle_timeout_minutes": app_config.session_idle_timeout_minutes,
        "rag_relevance_gate_enabled": cfg.rag_relevance_gate_enabled,
        "rag_relevance_threshold": cfg.rag_relevance_threshold,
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
    if "rag_relevance_gate_enabled" in payload:
        cfg.rag_relevance_gate_enabled = bool(payload["rag_relevance_gate_enabled"])
    if "rag_relevance_threshold" in payload:
        cfg.rag_relevance_threshold = int(payload["rag_relevance_threshold"])
    db.commit()
    return {"ok": True}


@router.get("/security/live")
def get_security_live(_: AdminUser = Depends(get_current_admin)) -> dict:
    """The presenter-facing live-demo override — process-memory only, not
    part of GuardrailConfig, see guardrails/service.py's module docstring
    for why it's kept deliberately separate from the persisted config.
    One of "enforce" | "monitor" | "off", or null when no override is
    active (the real per-checkpoint config from the Security tab applies,
    unmodified)."""
    return {"mode": get_demo_guardrail_mode()}


@router.put("/security/live")
def set_security_live(payload: dict, _: AdminUser = Depends(get_current_admin)) -> dict:
    mode = payload.get("mode")
    if mode is not None and mode not in DEMO_GUARDRAIL_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be null or one of {DEMO_GUARDRAIL_MODES}")
    set_demo_guardrail_mode(mode)
    return {"mode": get_demo_guardrail_mode()}
