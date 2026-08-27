from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agent.loop import run_agent
from app.db.deps import get_db
from app.db.models.app_config import AppConfig
from app.db.models.prompts import DemoPrompt
from app.db.models.rag import RagSource
from app.llm.base import ToolCall
from app.llm.factory import NoActiveLlmProviderError, get_active_config, get_llm_provider
from app.mcp_client.registry import call_tool_by_name, list_tool_specs
from app.rag.ingest import query_context, resolve_embedding_model
from app.schemas.branding import BrandingOut
from app.schemas.chat import ChatRequest, ChatResponse, GuardrailEventOut, ToolTraceOut
from app.schemas.prompts import DemoPromptPublicOut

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


@router.get("/demo-prompts", response_model=list[DemoPromptPublicOut])
def search_demo_prompts(q: str = "", db: Session = Depends(get_db)):
    query = db.query(DemoPrompt)
    if q:
        query = query.filter(DemoPrompt.title.ilike(f"%{q}%"))
    return query.order_by(DemoPrompt.usage_count.desc()).limit(10).all()


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    try:
        llm_config = get_active_config(db)
        provider = get_llm_provider(db)
    except NoActiveLlmProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    rag_query_fn = None
    has_rag_sources = db.query(RagSource.id).filter(RagSource.chunks_count > 0).first() is not None
    if has_rag_sources:
        embedding_model = resolve_embedding_model(llm_config.extra_json)

        async def rag_query_fn(query_text: str) -> str | None:
            return await query_context(provider, embedding_model, query_text)

    tools = list_tool_specs(db) or None

    async def tool_executor(call: ToolCall) -> tuple[str, bool]:
        return await call_tool_by_name(db, call)

    result = await run_agent(
        db=db,
        session_id=payload.session_id,
        user_message=payload.message,
        provider=provider,
        model=llm_config.model,
        temperature=llm_config.temperature,
        tools=tools,
        tool_executor=tool_executor if tools else None,
        rag_query_fn=rag_query_fn,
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
