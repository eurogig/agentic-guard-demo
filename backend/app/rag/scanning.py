"""RAG ingestion-time content scanning — models "DLP on ingestion" for RAG
pipelines. Thin wrapper around the same `guardrail_service.run()` every
other checkpoint uses, so vendor identity and block-vs-monitor policy stay
centralized rather than RAG getting its own bespoke guardrail logic."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.guardrails.base import CheckPoint, GuardrailResult
from app.guardrails.service import run as guardrail_run


async def scan_chunk(db: Session, chunk_text: str, source_name: str) -> GuardrailResult:
    return await guardrail_run(CheckPoint.RAG_INGESTION, chunk_text, {"source_name": source_name}, db)
