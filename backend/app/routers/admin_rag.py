from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models.app_config import AppConfig
from app.db.models.rag import RagSource
from app.llm.factory import NoActiveLlmProviderError, get_active_config, get_llm_provider
from app.rag.ingest import clear_all_sources, delete_source, ingest_bytes, resolve_embedding_model
from app.rag.seed_pack import generate_seed_pack
from app.schemas.rag import RagSourceOut, SeedPackRequest
from app.security.auth import get_current_admin
from app.security.crypto import DecryptionError

router = APIRouter(prefix="/api/admin/rag", tags=["admin-rag"], dependencies=[Depends(get_current_admin)])

_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB — generous for demo text/PDF docs, bounded to avoid abuse

_DECRYPTION_ERROR_DETAIL = (
    "The configured LLM provider's stored credential could not be decrypted "
    "(e.g. after a MASTER_KEY rotation). Re-enter its API key in the LLM admin tab."
)


def _require_llm(db: Session):
    try:
        cfg = get_active_config(db)
        provider = get_llm_provider(db)
    except NoActiveLlmProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except DecryptionError as exc:
        raise HTTPException(status_code=503, detail=_DECRYPTION_ERROR_DETAIL) from exc
    return cfg, provider


@router.get("/sources", response_model=list[RagSourceOut])
def list_sources(db: Session = Depends(get_db)):
    return db.query(RagSource).order_by(RagSource.created_at.desc()).all()


@router.post("/upload", response_model=RagSourceOut)
async def upload_source(file: UploadFile, db: Session = Depends(get_db)):
    cfg, provider = _require_llm(db)
    content = await file.read(_MAX_UPLOAD_BYTES + 1)
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB for this demo)")

    source = await ingest_bytes(
        db,
        provider,
        resolve_embedding_model(cfg.extra_json),
        source_name=file.filename or "uploaded document",
        original_filename=file.filename,
        content=content,
        source_type="uploaded",
    )
    return source


@router.post("/generate-seed-pack", response_model=RagSourceOut)
async def generate_seed_pack_endpoint(payload: SeedPackRequest, db: Session = Depends(get_db)):
    cfg, provider = _require_llm(db)
    app_config = AppConfig.get_singleton(db)
    text = await generate_seed_pack(provider, cfg.model, payload.topic, app_config.business_name)

    source = await ingest_bytes(
        db,
        provider,
        resolve_embedding_model(cfg.extra_json),
        source_name=payload.topic,
        original_filename=None,
        content=text.encode("utf-8"),
        source_type="generated",
    )
    return source


@router.delete("/sources/{source_id}")
def delete_source_endpoint(source_id: int, db: Session = Depends(get_db)):
    source = db.get(RagSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Not found")
    delete_source(db, source)
    return {"ok": True}


@router.delete("/sources")
def clear_all_endpoint(db: Session = Depends(get_db)):
    clear_all_sources(db)
    return {"ok": True}
