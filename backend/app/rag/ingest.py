"""RAG ingestion: extract text, chunk, scan, embed, store.

Fixes the old app's path-traversal bug (`os.path.join(upload_dir,
file.filename)` used the client-supplied filename verbatim). Here,
`stored_filename` is always server-generated (uuid4 hex + a safe
extension), and `original_filename` is kept only for display — it is never
used to build a filesystem path.
"""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models.rag import RagSource
from app.llm.base import LLMProvider
from app.rag.scanning import scan_chunk
from app.rag.vectorstore import VectorStore, get_vector_store

DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"
_CHUNK_SIZE_WORDS = 220
_CHUNK_OVERLAP_WORDS = 40
_ALLOWED_EXTENSIONS = {".txt", ".md", ".pdf"}


def resolve_embedding_model(llm_extra_json: dict) -> str:
    return llm_extra_json.get("embedding_model") or DEFAULT_EMBEDDING_MODEL


def _safe_extension(original_filename: str) -> str:
    ext = Path(original_filename).suffix.lower()
    return ext if ext in _ALLOWED_EXTENSIONS else ".txt"


def _upload_dir() -> Path:
    settings = get_settings()
    upload_dir = Path(settings.data_dir) / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir


def extract_text(stored_path: Path, extension: str) -> str:
    if extension == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(str(stored_path))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)
    return stored_path.read_text(encoding="utf-8", errors="replace")


def chunk_text(text: str, chunk_size: int = _CHUNK_SIZE_WORDS, overlap: int = _CHUNK_OVERLAP_WORDS) -> list[str]:
    words = text.split()
    if not words:
        return []
    chunks = []
    step = max(1, chunk_size - overlap)
    for start in range(0, len(words), step):
        chunk_words = words[start : start + chunk_size]
        if not chunk_words:
            break
        chunks.append(" ".join(chunk_words))
        if start + chunk_size >= len(words):
            break
    return chunks


async def ingest_bytes(
    db: Session,
    provider: LLMProvider,
    embedding_model: str,
    *,
    source_name: str,
    original_filename: Optional[str],
    content: bytes,
    source_type: str,  # "uploaded" | "generated"
    vector_store: Optional[VectorStore] = None,
) -> RagSource:
    vector_store = vector_store or get_vector_store()
    extension = _safe_extension(original_filename or f"{source_name}.txt")
    stored_filename = f"{uuid.uuid4().hex}{extension}"
    stored_path = _upload_dir() / stored_filename  # never derived from client-supplied filename

    stored_path.write_bytes(content)
    text = extract_text(stored_path, extension)
    content_hash = hashlib.sha256(content).hexdigest()

    source = RagSource(
        name=source_name,
        source_type=source_type,
        original_filename=original_filename,
        stored_filename=stored_filename,
        content_hash=content_hash,
        chunks_count=0,
        scan_status="pending",
    )
    db.add(source)
    db.flush()

    chunks = chunk_text(text)
    clean_chunks: list[str] = []
    any_flagged = False
    for chunk in chunks:
        guard = await scan_chunk(db, chunk, source_name)
        db.commit()
        if guard.action == "blocked":
            any_flagged = True
            continue
        clean_chunks.append(chunk)

    if clean_chunks:
        embeddings = await provider.embed(clean_chunks, embedding_model)
        ids = [f"{source.id}:{i}" for i in range(len(clean_chunks))]
        metadatas = [
            {"source_id": source.id, "source_name": source_name, "chunk_index": i} for i in range(len(clean_chunks))
        ]
        vector_store.add(ids=ids, documents=clean_chunks, embeddings=embeddings, metadatas=metadatas)

    source.chunks_count = len(clean_chunks)
    source.scan_status = "flagged" if any_flagged else ("clean" if chunks else "skipped")
    db.commit()
    return source


def delete_source(db: Session, source: RagSource, vector_store: Optional[VectorStore] = None) -> None:
    vector_store = vector_store or get_vector_store()
    vector_store.delete_by_metadata("source_id", source.id)
    if source.stored_filename:
        stored_path = _upload_dir() / source.stored_filename
        stored_path.unlink(missing_ok=True)
    db.delete(source)
    db.commit()


def clear_all_sources(db: Session, vector_store: Optional[VectorStore] = None) -> None:
    vector_store = vector_store or get_vector_store()
    vector_store.clear_all()
    for source in db.query(RagSource).all():
        if source.stored_filename:
            (_upload_dir() / source.stored_filename).unlink(missing_ok=True)
        db.delete(source)
    db.commit()


async def query_context(
    provider: LLMProvider,
    embedding_model: str,
    query_text: str,
    top_k: int = 4,
    vector_store: Optional[VectorStore] = None,
) -> Optional[str]:
    """Returns a formatted context block for injection into the system
    prompt, or None if there's nothing relevant (or no sources at all)."""
    vector_store = vector_store or get_vector_store()
    [query_embedding] = await provider.embed([query_text], embedding_model)
    hits = vector_store.query(query_embedding, top_k)
    if not hits:
        return None
    parts = [f"[{i + 1}] {hit.document}" for i, hit in enumerate(hits)]
    return "Context information:\n" + "\n\n".join(parts)
