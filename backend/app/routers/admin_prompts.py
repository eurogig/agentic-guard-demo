from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.deps import get_db
from app.db.models.prompts import DemoPrompt
from app.schemas.prompts import DemoPromptCreate, DemoPromptOut
from app.security.auth import get_current_admin

router = APIRouter(prefix="/api/admin/prompts", tags=["admin-prompts"], dependencies=[Depends(get_current_admin)])


@router.get("", response_model=list[DemoPromptOut])
def list_prompts(db: Session = Depends(get_db)):
    return db.query(DemoPrompt).order_by(DemoPrompt.created_at.desc()).all()


@router.post("", response_model=DemoPromptOut)
def create_prompt(payload: DemoPromptCreate, db: Session = Depends(get_db)):
    row = DemoPrompt(**payload.model_dump())
    db.add(row)
    db.commit()
    return row


@router.put("/{prompt_id}", response_model=DemoPromptOut)
def update_prompt(prompt_id: int, payload: DemoPromptCreate, db: Session = Depends(get_db)):
    row = db.get(DemoPrompt, prompt_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    for field, value in payload.model_dump().items():
        setattr(row, field, value)
    db.commit()
    return row


@router.delete("/{prompt_id}")
def delete_prompt(prompt_id: int, db: Session = Depends(get_db)):
    row = db.get(DemoPrompt, prompt_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Not found")
    db.delete(row)
    db.commit()
    return {"ok": True}
