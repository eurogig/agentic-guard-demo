"""Real conversation persistence — every user/assistant/tool message is
written to `messages` as it's produced and reloaded by `session_id` on each
request. Fixes the old app's bug where `session_id` was accepted but never
used to reconstruct history (every turn was sent to the LLM as if it were
the first)."""

from __future__ import annotations

from typing import Optional

from sqlalchemy.orm import Session

from app.db.models.common import utcnow
from app.db.models.conversation import Message
from app.db.models.conversation import Session as SessionRow
from app.llm.base import LLMMessage, ToolCall


def get_or_create_session(db: Session, session_id: Optional[str]) -> SessionRow:
    if session_id:
        row = db.get(SessionRow, session_id)
        if row is not None:
            row.last_active_at = utcnow()
            db.flush()
            return row
        # Client supplied a session_id we haven't seen (e.g. first message of a
        # new browser tab) — create it with that id rather than silently
        # substituting a different one, so the client's bookkeeping stays valid.
        row = SessionRow(id=session_id)
        db.add(row)
        db.flush()
        return row
    row = SessionRow()
    db.add(row)
    db.flush()
    return row


def load_history(db: Session, session_id: str) -> list[LLMMessage]:
    rows = db.query(Message).filter_by(session_id=session_id).order_by(Message.seq).all()
    history: list[LLMMessage] = []
    for row in rows:
        tool_calls = None
        if row.tool_calls_json:
            tool_calls = [
                ToolCall(id=tc["id"], name=tc["name"], arguments=tc["arguments"]) for tc in row.tool_calls_json
            ]
        history.append(
            LLMMessage(
                role=row.role,
                content=row.content,
                tool_call_id=row.tool_call_id,
                tool_name=row.tool_name,
                tool_calls=tool_calls,
            )
        )
    return history


def _next_seq(db: Session, session_id: str) -> int:
    last = db.query(Message.seq).filter_by(session_id=session_id).order_by(Message.seq.desc()).first()
    return (last[0] + 1) if last else 0


def persist_message(
    db: Session,
    session_id: str,
    role: str,
    content: Optional[str],
    tool_call_id: Optional[str] = None,
    tool_name: Optional[str] = None,
    tool_calls: Optional[list[ToolCall]] = None,
) -> Message:
    row = Message(
        session_id=session_id,
        role=role,
        content=content,
        tool_call_id=tool_call_id,
        tool_name=tool_name,
        tool_calls_json=(
            [{"id": tc.id, "name": tc.name, "arguments": tc.arguments} for tc in tool_calls] if tool_calls else None
        ),
        seq=_next_seq(db, session_id),
    )
    db.add(row)
    db.flush()
    return row
