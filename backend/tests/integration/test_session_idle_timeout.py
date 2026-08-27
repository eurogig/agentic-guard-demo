"""Covers session idle-timeout — previously there was no expiry at all, so
a session begun once would accumulate and reload history forever no matter
how long ago it was last touched."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.agent.loop import run_agent
from app.db.models.app_config import AppConfig
from app.db.models.common import utcnow
from app.db.models.conversation import Session as SessionRow
from app.llm.base import LLMProvider, LLMResponse


class _EchoTurnCountProvider(LLMProvider):
    def supports_tools(self, model):
        return True

    async def chat(self, messages, tools, model, temperature):
        n_user_turns = sum(1 for m in messages if m.role == "user")
        return LLMResponse(content=f"seen {n_user_turns} user turn(s)", tool_calls=[], finish_reason="stop")


@pytest.mark.asyncio
async def test_session_survives_activity_within_the_timeout(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _EchoTurnCountProvider()

    r1 = await run_agent(db, None, "hello", provider, "fake-model", None)
    assert r1.session_reset is False

    r2 = await run_agent(db, r1.session_id, "again", provider, "fake-model", None)
    assert r2.session_id == r1.session_id
    assert r2.session_reset is False
    assert "2 user turn" in r2.response
    db.close()


@pytest.mark.asyncio
async def test_session_resets_after_idle_timeout(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _EchoTurnCountProvider()

    app_config = AppConfig.get_singleton(db)
    app_config.session_idle_timeout_minutes = 30
    db.commit()

    r1 = await run_agent(db, None, "hello", provider, "fake-model", None)

    # Simulate the session having gone idle past the timeout.
    row = db.get(SessionRow, r1.session_id)
    row.last_active_at = utcnow() - timedelta(minutes=31)
    db.commit()

    r2 = await run_agent(db, r1.session_id, "are you still there?", provider, "fake-model", None)

    assert r2.session_reset is True
    assert r2.session_id != r1.session_id, "a reset must issue a fresh id, not reuse the stale one"
    assert "1 user turn" in r2.response, "the new session must not see the expired session's history"

    # And the fresh session behaves normally afterward.
    r3 = await run_agent(db, r2.session_id, "one more", provider, "fake-model", None)
    assert r3.session_reset is False
    assert r3.session_id == r2.session_id
    assert "2 user turn" in r3.response
    db.close()
