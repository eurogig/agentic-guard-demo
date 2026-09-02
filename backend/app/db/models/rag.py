"""RAG source metadata. Actual chunk vectors live in the vector store
(Chroma by default, behind app.rag.vectorstore.VectorStore) — this table
tracks provenance, scan status, and the server-generated on-disk filename.

`stored_filename` (never the client-supplied `original_filename`) is what
gets used for any filesystem path — fixes the old app's path-traversal bug
where `os.path.join(upload_dir, file.filename)` used the client filename
verbatim.
"""

from __future__ import annotations

from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.models.common import TimestampMixin


class RagSource(Base, TimestampMixin):
    __tablename__ = "rag_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(String(16), nullable=False)  # "uploaded" | "generated"
    original_filename: Mapped[str] = mapped_column(String(500), nullable=True)  # display only, never used as a path
    stored_filename: Mapped[str] = mapped_column(String(64), nullable=True)  # server-generated UUID-based name
    content_hash: Mapped[str] = mapped_column(String(64), nullable=True)
    # Bare extension without the dot ("txt"/"md"/"pdf"/"csv") -- lets the
    # admin UI show a type badge and lets future type-aware logic branch
    # without re-deriving it from original_filename.
    content_type: Mapped[str] = mapped_column(String(16), nullable=True)
    chunks_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    scan_status: Mapped[str] = mapped_column(String(16), default="pending", nullable=False)
    # "pending" | "clean" | "flagged" | "skipped"
    # CSV-only structured facts, used to answer aggregate questions ("how many
    # rows are there") from ground truth instead of semantic retrieval luck --
    # both stay None for non-CSV sources.
    row_count: Mapped[int] = mapped_column(Integer, nullable=True)
    columns_json: Mapped[str] = mapped_column(Text, nullable=True)  # JSON-encoded list[str] of column headers
