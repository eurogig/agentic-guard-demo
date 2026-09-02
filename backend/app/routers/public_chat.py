from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.agent.loop import run_agent
from app.db.deps import get_db
from app.db.models.app_config import AppConfig
from app.db.models.prompts import DemoPrompt
from app.db.models.rag import RagSource
from app.guardrails.factory import get_guardrail_config
from app.llm.base import ToolCall
from app.llm.factory import NoActiveLlmProviderError, get_active_config, get_llm_provider
from app.mcp_client.registry import call_tool_by_name, list_tool_specs
from app.rag.ingest import combine_context, query_context, resolve_embedding_model, structured_facts
from app.schemas.branding import BrandingOut
from app.schemas.chat import ChatRequest, ChatResponse, GuardrailEventOut, ToolTraceOut
from app.schemas.prompts import DemoPromptPublicOut
from app.security.crypto import DecryptionError

_DECRYPTION_ERROR_DETAIL = (
    "The configured LLM provider's stored credential could not be decrypted "
    "(e.g. after a MASTER_KEY rotation). Re-enter its API key in the LLM admin tab."
)

# No admin auth dependency here on purpose — these are the public-facing
# demo surfaces (landing page branding + chat). Every response model is a
# narrow, hand-picked DTO; nothing here ever touches `Credential` rows.
router = APIRouter(prefix="/api/public", tags=["public"])


@router.get("/branding", response_model=BrandingOut)
def get_branding(db: Session = Depends(get_db)) -> BrandingOut:
    cfg = AppConfig.get_singleton(db)
    db.commit()
    return BrandingOut.from_config(cfg)


@router.get("/demo-prompts", response_model=list[DemoPromptPublicOut])
def search_demo_prompts(q: str = "", db: Session = Depends(get_db)):
    query = db.query(DemoPrompt)
    if q:
        query = query.filter(DemoPrompt.title.ilike(f"%{q}%"))
    return query.order_by(DemoPrompt.usage_count.desc()).limit(10).all()


@router.post("/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: Session = Depends(get_db)) -> ChatResponse:
    # If this message came from selecting a demo-prompt suggestion, and
    # that prompt has a preferred provider/model, apply it as a
    # per-request override -- resolves a SPECIFIC row regardless of
    # is_active, never mutates which provider is globally active (see
    # get_active_config's override_config_id). Falls through to the
    # normal active-provider behavior unchanged if prompt_id is absent or
    # the prompt has no preference.
    demo_prompt = db.get(DemoPrompt, payload.prompt_id) if payload.prompt_id is not None else None
    override_config_id = demo_prompt.preferred_llm_provider_id if demo_prompt else None

    try:
        llm_config = get_active_config(db, override_config_id)
        provider = get_llm_provider(db, override_config_id)
    except NoActiveLlmProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DecryptionError as exc:
        raise HTTPException(status_code=503, detail=_DECRYPTION_ERROR_DETAIL) from exc

    effective_model = demo_prompt.preferred_model if (demo_prompt and demo_prompt.preferred_model) else llm_config.model

    rag_query_fn = None
    has_rag_sources = db.query(RagSource.id).filter(RagSource.chunks_count > 0).first() is not None
    facts = structured_facts(db)
    if has_rag_sources or facts is not None:
        embedding_model = resolve_embedding_model(llm_config.extra_json)
        guardrail_cfg = get_guardrail_config(db)
        # Opt-in relevance gate, default off (Security tab) -- see
        # RAG_DESIGN.md for why unfiltered top-k is the deliberate default.
        min_similarity = guardrail_cfg.rag_relevance_threshold / 100 if guardrail_cfg.rag_relevance_gate_enabled else None

        async def rag_query_fn(query_text: str) -> str | None:
            semantic = (
                await query_context(provider, embedding_model, query_text, min_similarity=min_similarity)
                if has_rag_sources
                else None
            )
            return combine_context(facts, semantic)

    tools = list_tool_specs(db) or None

    async def tool_executor(call: ToolCall) -> tuple[str, bool]:
        return await call_tool_by_name(db, call)

    result = await run_agent(
        db=db,
        session_id=payload.session_id,
        user_message=payload.message,
        provider=provider,
        model=effective_model,
        temperature=llm_config.temperature,
        tools=tools,
        tool_executor=tool_executor if tools else None,
        rag_query_fn=rag_query_fn,
    )

    return ChatResponse(
        session_id=result.session_id,
        response=result.response,
        stopped_reason=result.stopped_reason,
        session_reset=result.session_reset,
        answered_by_provider=llm_config.display_name,
        answered_by_model=effective_model,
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
