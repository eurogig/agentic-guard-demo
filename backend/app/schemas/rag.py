from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class RagSourceOut(BaseModel):
    id: int
    name: str
    source_type: str
    original_filename: str | None
    content_type: str | None
    chunks_count: int
    scan_status: str
    row_count: int | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SeedPackRequest(BaseModel):
    topic: str
    industry: str = ""
    doc_type: str = "knowledge_base_article"


class SeedPackPreview(BaseModel):
    topic: str
    industry: str
    doc_type: str
    content: str


class StoreSeedPackRequest(BaseModel):
    topic: str
    content: str
