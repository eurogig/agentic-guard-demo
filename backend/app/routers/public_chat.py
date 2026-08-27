from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agent.loop import run_agent
from app.db.deps import get_db
from app.db.models.app_config import AppConfig
from app.llm.factory import NoActiveLlmProviderError, get_active_config, get_llm_provider
from app.schemas.branding import BrandingOut
from app.schemas.chat import ChatRequest, ChatResponse, GuardrailEventOut, ToolTraceOut

# No admin auth dependency here on purpose — these are the public-facing
# demo surfaces (landing page branding + chat). Every response model is a
# narrow, hand-picked DTO; nothing here ever touches `Credential` rows.
router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/branding", response_model=BrandingOut)
def get_branding(db: Session = Depends(get_db)) -> BrandingOut:
    cfg = AppConfig.get_singleton(db)
    db.commit()
    return BrandingOut(
        business_name=cfg.business_name,
        tagline=cfg.tagline,
        hero_text=cfg.hero_text,
        hero_image_url=cfg.hero_image_url,
        logo_url=cfg.logo_url,
        theme=cfg.theme,
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    try:
        llm_config = get_active_config(db)
        provider = get_llm_provider(db)
    except NoActiveLlmProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    # Tool wiring (MCP client + registered tool_servers) lands in Phase 4;
    # until then this is ordinary guardrailed, memory-having chat.
    result = await run_agent(
        db=db,
        session_id=payload.session_id,
        user_message=payload.message,
        provider=provider,
        model=llm_config.model,
        temperature=llm_config.temperature,
        tools=None,
        tool_executor=None,
    )

    return ChatResponse(
        session_id=result.session_id,
        response=result.response,
        stopped_reason=result.stopped_reason,
        guardrail_events=[
            GuardrailEventOut(
                checkpoint=g.checkpoint.value if hasattr(g.checkpoint, "value") else g.checkpoint,
                provider=g.provider,
                mode=g.mode.value if hasattr(g.mode, "value") else g.mode,
                flagged=g.flagged,
                action=g.action,
                breakdown=g.breakdown,
            )
            for g in result.guardrail_events
        ],
        tool_traces=[
            ToolTraceOut(
                tool_name=t.tool_name,
                arguments=t.arguments,
                result_text=t.result_text,
                status=t.status,
                duration_ms=t.duration_ms,
            )
            for t in result.tool_traces
        ],
    )
