"""Config export/import. See app/schemas/transfer.py's module docstring
for the safety principle: import always re-uses the exact same
schema/router function a normal admin action already goes through, never a
separate unvalidated bulk-write path."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models.app_config import AppConfig
from app.db.models.auth import AdminUser
from app.db.models.llm import LlmProviderConfig
from app.db.models.prompts import DemoPrompt
from app.db.models.tools import ToolServer
from app.guardrails.factory import get_guardrail_config
from app.routers.admin_config import (
    create_llm_config,
    update_agent_behavior,
    update_branding,
    update_llm_config,
    update_security_config,
)
from app.routers.admin_prompts import create_prompt, update_prompt
from app.routers.admin_tools import create_tool_server
from app.schemas.llm import LlmProviderConfigCreate, LlmProviderConfigUpdate
from app.schemas.prompts import DemoPromptCreate
from app.schemas.tools import ToolServerCreate
from app.schemas.transfer import (
    ALL_SECTIONS,
    ConfigBundle,
    DemoPromptSection,
    ExportRequest,
    ImportReport,
    LlmProviderRef,
    LlmProviderSection,
    SectionReport,
    ToolServerSection,
    TransferSections,
)
from app.security.auth import get_current_admin

router = APIRouter(prefix="/api/admin/config", tags=["admin-transfer"], dependencies=[Depends(get_current_admin)])


# ---- Export ----


def _export_branding(cfg: AppConfig) -> dict:
    return {
        "business_name": cfg.business_name,
        "tagline": cfg.tagline,
        "hero_text": cfg.hero_text,
        "hero_image_url": cfg.hero_image_url,
        "logo_url": cfg.logo_url,
        "theme": cfg.theme,
        "cta_text": cfg.cta_text,
        "features": cfg.features_json,
    }


def _export_agent_behavior(cfg: AppConfig) -> dict:
    return {
        "system_prompt": cfg.system_prompt,
        "agent_max_iterations": cfg.agent_max_iterations,
        "agent_timeout_seconds": cfg.agent_timeout_seconds,
    }


def _export_security(db: Session) -> dict:
    gcfg = get_guardrail_config(db)
    return {
        "provider": gcfg.provider,
        "enabled_checkpoints": gcfg.enabled_checkpoints,
        "mode_per_checkpoint": gcfg.mode_per_checkpoint,
        "rag_relevance_gate_enabled": gcfg.rag_relevance_gate_enabled,
        "rag_relevance_threshold": gcfg.rag_relevance_threshold,
    }


def _export_llm_providers(db: Session) -> list[dict]:
    return [
        {
            "kind": row.kind,
            "provider": row.provider,
            "nickname": row.nickname,
            "base_url": row.base_url,
            "model": row.model,
            "temperature": row.temperature,
            "extra_json": row.extra_json,
        }
        for row in db.query(LlmProviderConfig).all()
    ]


def _export_tool_servers(db: Session) -> list[dict]:
    out = []
    for server in db.query(ToolServer).all():
        if server.runtime_backend == "external":
            out.append(
                {
                    "name": server.name,
                    "runtime_backend": server.runtime_backend,
                    "transport": server.transport,
                    "enabled": server.enabled,
                    "allowed_endpoint": server.allowed_endpoint,
                }
            )
            continue
        spec = server.launch_spec_json or {}
        out.append(
            {
                "name": server.name,
                "runtime_backend": server.runtime_backend,
                "transport": server.transport,
                "enabled": server.enabled,
                "image": spec.get("image", ""),
                "args": spec.get("args", []),
                "volumes": spec.get("volumes", []),
                "network_isolation": spec.get("network_isolation", True),
                "permission_profile": spec.get("permission_profile"),
                "container_port": spec.get("container_port", 8000),
                "read_only_rootfs": spec.get("read_only_rootfs", False),
            }
        )
    return out


def _provider_ref(db: Session, provider_id: int | None) -> dict | None:
    if provider_id is None:
        return None
    row = db.get(LlmProviderConfig, provider_id)
    if row is None:
        return None
    return {"kind": row.kind, "provider": row.provider, "nickname": row.nickname}


def _export_demo_prompts(db: Session) -> list[dict]:
    return [
        {
            "title": p.title,
            "content": p.content,
            "category": p.category,
            "tags": p.tags,
            "is_malicious": p.is_malicious,
            "preferred_llm_provider_ref": _provider_ref(db, p.preferred_llm_provider_id),
            "preferred_model": p.preferred_model,
        }
        for p in db.query(DemoPrompt).all()
    ]


@router.post("/export", response_model=ConfigBundle)
def export_config(
    payload: ExportRequest, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
) -> ConfigBundle:
    requested = set(payload.sections) if payload.sections else set(ALL_SECTIONS)
    app_config = AppConfig.get_singleton(db)
    sections: dict = {}
    if "branding" in requested:
        sections["branding"] = _export_branding(app_config)
    if "agent_behavior" in requested:
        sections["agent_behavior"] = _export_agent_behavior(app_config)
    if "security" in requested:
        sections["security"] = _export_security(db)
    if "llm_providers" in requested:
        sections["llm_providers"] = _export_llm_providers(db)
    if "tool_servers" in requested:
        sections["tool_servers"] = _export_tool_servers(db)
    if "demo_prompts" in requested:
        sections["demo_prompts"] = _export_demo_prompts(db)
    db.commit()
    return ConfigBundle(sections=TransferSections(**sections))


# ---- Import ----


def _import_llm_providers(db: Session, items: list[LlmProviderSection]) -> SectionReport:
    report = SectionReport()
    for i, item in enumerate(items):
        try:
            existing = (
                db.query(LlmProviderConfig)
                .filter_by(kind=item.kind, provider=item.provider, nickname=item.nickname)
                .one_or_none()
            )
            if existing is not None:
                update_llm_config(
                    existing.id,
                    LlmProviderConfigUpdate(
                        base_url=item.base_url,
                        model=item.model,
                        temperature=item.temperature,
                        extra_json=item.extra_json,
                    ),
                    db,
                )
                report.updated += 1
            else:
                # Never carries a credential or activates itself, regardless of
                # what the source install's row looked like -- the admin must
                # add a key and activate it deliberately on this install.
                create_llm_config(
                    LlmProviderConfigCreate(
                        kind=item.kind,
                        provider=item.provider,
                        nickname=item.nickname,
                        base_url=item.base_url,
                        model=item.model,
                        temperature=item.temperature,
                        extra_json=item.extra_json,
                        api_key=None,
                        is_active=False,
                    ),
                    db,
                )
                report.created += 1
        except HTTPException as exc:
            report.errors.append(f"llm_providers[{i}] {item.provider!r}: {exc.detail}")
    return report


def _import_tool_servers(db: Session, items: list[ToolServerSection]) -> SectionReport:
    report = SectionReport()
    for i, item in enumerate(items):
        existing = db.query(ToolServer).filter_by(name=item.name).one_or_none()
        if existing is not None:
            # Never overwritten/recreated -- could mean tearing down a
            # running container. Reported, not silently dropped.
            report.skipped += 1
            report.errors.append(f"tool_servers[{i}] {item.name!r}: already exists, skipped")
            continue
        try:
            create_tool_server(
                ToolServerCreate(
                    name=item.name,
                    runtime_backend=item.runtime_backend,
                    transport=item.transport,
                    enabled=item.enabled,
                    image=item.image,
                    args=item.args,
                    volumes=item.volumes,
                    network_isolation=item.network_isolation,
                    permission_profile=item.permission_profile,
                    container_port=item.container_port,
                    read_only_rootfs=item.read_only_rootfs,
                    allowed_endpoint=item.allowed_endpoint,
                ),
                db,
            )
            report.created += 1
        except HTTPException as exc:
            # Same SSRF allow-list / volume-path validation as the Tools tab
            # runs here -- a bad entry is rejected, not silently created.
            report.errors.append(f"tool_servers[{i}] {item.name!r}: {exc.detail}")
    return report


def _resolve_provider_ref(db: Session, ref: LlmProviderRef | None) -> int | None:
    if ref is None:
        return None
    row = (
        db.query(LlmProviderConfig)
        .filter_by(kind=ref.kind, provider=ref.provider, nickname=ref.nickname)
        .one_or_none()
    )
    return row.id if row else None


def _import_demo_prompts(db: Session, items: list[DemoPromptSection]) -> SectionReport:
    report = SectionReport()
    for i, item in enumerate(items):
        provider_id = _resolve_provider_ref(db, item.preferred_llm_provider_ref)
        if item.preferred_llm_provider_ref is not None and provider_id is None:
            report.errors.append(
                f"demo_prompts[{i}] {item.title!r}: preferred_llm_provider_ref did not match any "
                f"provider on this install, left unset"
            )
        payload = DemoPromptCreate(
            title=item.title,
            content=item.content,
            category=item.category,
            tags=item.tags,
            is_malicious=item.is_malicious,
            preferred_llm_provider_id=provider_id,
            preferred_model=item.preferred_model,
        )
        existing = db.query(DemoPrompt).filter_by(title=item.title).one_or_none()
        if existing is not None:
            update_prompt(existing.id, payload, db)
            report.updated += 1
        else:
            create_prompt(payload, db)
            report.created += 1
    return report


@router.post("/import", response_model=ImportReport)
def import_config(
    bundle: ConfigBundle, db: Session = Depends(get_db), _: AdminUser = Depends(get_current_admin)
) -> ImportReport:
    if bundle.export_version != 1:
        raise HTTPException(
            status_code=400, detail=f"Unsupported export_version {bundle.export_version} (expected 1)"
        )

    sections = bundle.sections
    report = ImportReport()

    if sections.branding is not None:
        try:
            update_branding(sections.branding, db)
            report.branding = SectionReport(updated=1)
        except HTTPException as exc:
            report.branding = SectionReport(errors=[str(exc.detail)])

    if sections.agent_behavior is not None:
        try:
            update_agent_behavior(sections.agent_behavior, db)
            report.agent_behavior = SectionReport(updated=1)
        except HTTPException as exc:
            report.agent_behavior = SectionReport(errors=[str(exc.detail)])

    if sections.security is not None:
        try:
            update_security_config(sections.security.model_dump(exclude_unset=True), db)
            report.security = SectionReport(updated=1)
        except HTTPException as exc:
            report.security = SectionReport(errors=[str(exc.detail)])

    # llm_providers before demo_prompts: prompt provider-refs resolve
    # against rows created earlier in this same import.
    if sections.llm_providers is not None:
        report.llm_providers = _import_llm_providers(db, sections.llm_providers)

    if sections.tool_servers is not None:
        report.tool_servers = _import_tool_servers(db, sections.tool_servers)

    if sections.demo_prompts is not None:
        report.demo_prompts = _import_demo_prompts(db, sections.demo_prompts)

    return report
