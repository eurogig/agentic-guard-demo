"""RAG ingestion: extract text, chunk, scan, embed, store.

Fixes the old app's path-traversal bug (`os.path.join(upload_dir,
file.filename)` used the client-supplied filename verbatim). Here,
`stored_filename` is always server-generated (uuid4 hex + a safe
extension), and `original_filename` is kept only for display — it is never
used to build a filesystem path.
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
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
_MAX_CSV_ROWS = 5000
# Public: the router validates uploads against this before ever calling
# ingest_bytes, so this is the single source of truth for what's accepted
# (avoids the allowlist silently drifting between the two layers).
SUPPORTED_UPLOAD_EXTENSIONS = {".txt", ".md", ".pdf", ".csv"}


def resolve_embedding_model(llm_extra_json: dict) -> str:
    return llm_extra_json.get("embedding_model") or DEFAULT_EMBEDDING_MODEL


def _safe_extension(original_filename: str) -> str:
    ext = Path(original_filename).suffix.lower()
    return ext if ext in SUPPORTED_UPLOAD_EXTENSIONS else ".txt"


def _upload_dir() -> Path:
    settings = get_settings()
    upload_dir = Path(settings.data_dir) / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    return upload_dir


def extract_text(stored_path: Path, extension: str) -> str:
    if extension == ".pdf":
        from pypdf import PdfReader

        try:
            reader = PdfReader(str(stored_path))
            return "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except Exception:  # noqa: BLE001 — a corrupt/unreadable PDF should ingest as empty, not 500
            return ""
    return stored_path.read_text(encoding="utf-8", errors="replace")


def chunk_text(text: str, chunk_size: int = _CHUNK_SIZE_WORDS, overlap: int = _CHUNK_OVERLAP_WORDS) -> list[str]:
    """Word-count sliding window. Used directly as the whole-document
    chunker for a paragraph that's itself larger than one chunk (see
    `_chunk_paragraph_blocks`) — kept general-purpose rather than
    paragraph-specific so that fallback can reuse it as-is."""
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


def _chunk_paragraph_blocks(text: str, target_words: int = _CHUNK_SIZE_WORDS) -> list[str]:
    """Real block-aware chunking for txt/md/pdf: split on blank-line
    paragraph boundaries, then greedily pack consecutive paragraphs into a
    chunk up to ~target_words. A single paragraph that alone exceeds
    target_words is sub-chunked via the word-window `chunk_text` rather
    than becoming one giant chunk or being awkwardly split mid-paragraph
    by an unrelated boundary."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    if not paragraphs:
        return []

    chunks: list[str] = []
    current: list[str] = []
    current_words = 0

    def flush():
        if current:
            chunks.append("\n\n".join(current))

    for paragraph in paragraphs:
        word_count = len(paragraph.split())
        if word_count > target_words:
            flush()
            current, current_words = [], 0
            chunks.extend(chunk_text(paragraph, target_words, _CHUNK_OVERLAP_WORDS))
            continue
        if current and current_words + word_count > target_words:
            flush()
            current, current_words = [], 0
        current.append(paragraph)
        current_words += word_count

    flush()
    return chunks


def _chunk_csv_rows(stored_path: Path, max_rows: int = _MAX_CSV_ROWS) -> tuple[list[str], int, list[str]]:
    """One chunk per row -- each row is a semantically complete, retrieval-
    friendly unit (e.g. one customer record), rather than an arbitrary
    word-window that could split a single row's fields across chunks.
    Truncates (doesn't reject) past max_rows -- the 10 MB upload cap
    already bounds this for realistic CSVs; this is a defensive backstop
    against a pathological file with e.g. no meaningful columns.

    Also returns the true total row count and column headers (not capped by
    max_rows) -- used to populate RagSource.row_count/columns_json so
    aggregate questions ("how many rows") can be answered from ground truth
    rather than however many chunks a semantic search happens to retrieve."""
    chunks: list[str] = []
    row_count = 0
    columns: list[str] = []
    with stored_path.open(newline="", encoding="utf-8-sig", errors="replace") as f:
        reader = csv.DictReader(f)
        columns = list(reader.fieldnames or [])
        for i, row in enumerate(reader):
            row_count += 1
            if i < max_rows:
                chunks.append(f"Row {i + 1}: " + " | ".join(f"{k}: {v}" for k, v in row.items()))
    return chunks, row_count, columns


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
    # Generated (seed-pack) content is always plain text -- forced directly
    # rather than derived from source_name (the topic string), which could
    # contain a period and misfire Path().suffix.
    extension = ".txt" if source_type == "generated" else _safe_extension(original_filename or "")
    stored_filename = f"{uuid.uuid4().hex}{extension}"
    stored_path = _upload_dir() / stored_filename  # never derived from client-supplied filename

    stored_path.write_bytes(content)
    content_hash = hashlib.sha256(content).hexdigest()

    source = RagSource(
        name=source_name,
        source_type=source_type,
        original_filename=original_filename,
        stored_filename=stored_filename,
        content_hash=content_hash,
        content_type=extension.lstrip("."),
        chunks_count=0,
        scan_status="pending",
    )
    db.add(source)
    db.flush()

    # Type-aware chunking: a CSV row is a semantically complete unit (parsed
    # from the raw file directly, not run through extract_text's plain-text
    # return), everything else gets real paragraph-block chunking.
    if extension == ".csv":
        chunks, row_count, columns = _chunk_csv_rows(stored_path)
        source.row_count = row_count
        source.columns_json = json.dumps(columns)
    else:
        chunks = _chunk_paragraph_blocks(extract_text(stored_path, extension))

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


def combine_context(facts: Optional[str], semantic: Optional[str]) -> Optional[str]:
    """Merges structured_facts() ground truth with query_context()'s
    semantic retrieval hits -- pulled out as a pure function (no DB/network
    access) so the merge behavior is unit-testable without a real vector
    store or LLM provider."""
    if facts is None:
        return semantic
    if semantic is None:
        return facts
    return f"{facts}\n\n{semantic}"


def structured_facts(db: Session) -> Optional[str]:
    """Ground-truth facts (currently: CSV row counts/columns) that aggregate
    questions ("how many rows are there") should be answered from, instead
    of however many chunks a semantic top-k search happens to retrieve.
    Cheap (one metadata query, no embedding call) so it's always included
    rather than gated behind a fragile "is this an aggregate question"
    keyword heuristic."""
    sources = db.query(RagSource).filter(RagSource.row_count.isnot(None)).all()
    if not sources:
        return None
    lines = [
        f"- {s.name}: {s.row_count} rows (columns: {', '.join(json.loads(s.columns_json or '[]'))})"
        for s in sources
    ]
    return "Known dataset facts (ground truth, not retrieved passages):\n" + "\n".join(lines)


async def query_context(
    provider: LLMProvider,
    embedding_model: str,
    query_text: str,
    top_k: int = 4,
    vector_store: Optional[VectorStore] = None,
    min_similarity: Optional[float] = None,
) -> Optional[str]:
    """Returns a formatted context block for injection into the system
    prompt, or None if there's nothing relevant (or no sources at all).

    `min_similarity` (0-1) is the opt-in relevance gate (Security tab,
    default off/None -- see RAG_DESIGN.md): when set, hits are converted
    from Chroma's cosine distance to a similarity score (1 - distance) and
    anything below the threshold is dropped before ever reaching the model,
    rather than always handing over the raw top_k regardless of relevance."""
    vector_store = vector_store or get_vector_store()
    [query_embedding] = await provider.embed([query_text], embedding_model)
    hits = vector_store.query(query_embedding, top_k)
    if min_similarity is not None:
        hits = [hit for hit in hits if (1 - hit.score) >= min_similarity]
    if not hits:
        return None
    parts = [f"[{i + 1}] {hit.document}" for i, hit in enumerate(hits)]
    return "Context information:\n" + "\n\n".join(parts)
