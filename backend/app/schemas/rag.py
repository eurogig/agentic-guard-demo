from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class RagSourceOut(BaseModel):
    id: int
    name: str
    source_type: str
    original_filename: str | None
    chunks_count: int
    scan_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SeedPackRequest(BaseModel):
    topic: str
