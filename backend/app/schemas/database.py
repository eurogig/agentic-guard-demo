from __future__ import annotations

from pydantic import BaseModel


class TableInfoOut(BaseModel):
    name: str
    row_count: int
