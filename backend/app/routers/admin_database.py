"""Admin endpoints for the shared SQLite database backing the `customers`
MCP tool -- separate from app/routers/admin_rag.py on purpose, since this
data is only ever reachable via a screened tool call, never injected into
context like RAG. See app/database_tool/manager.py and RAG_DESIGN.md.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from app.database_tool.manager import TableNotFoundError, delete_table, list_tables, reset_database, upload_csv_as_table
from app.schemas.database import TableInfoOut
from app.security.auth import get_current_admin

router = APIRouter(prefix="/api/admin/database", tags=["admin-database"], dependencies=[Depends(get_current_admin)])

_MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # matches admin_rag.py's upload cap


@router.get("/tables", response_model=list[TableInfoOut])
def list_tables_endpoint():
    return list_tables()


@router.post("/upload-csv", response_model=TableInfoOut)
async def upload_csv_endpoint(file: UploadFile):
    extension = Path(file.filename or "").suffix.lower()
    if extension != ".csv":
        raise HTTPException(status_code=400, detail=f"Only .csv is supported here (got {extension or '(none)'!r})")

    content = await file.read(_MAX_UPLOAD_BYTES + 1)
    if len(content) > _MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File too large (max 10 MB for this demo)")
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="File is empty")

    return upload_csv_as_table(file.filename, content)


@router.delete("/tables/{name}")
def delete_table_endpoint(name: str):
    try:
        delete_table(name)
    except TableNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True}


@router.post("/reset", response_model=TableInfoOut)
def reset_database_endpoint():
    return reset_database()
