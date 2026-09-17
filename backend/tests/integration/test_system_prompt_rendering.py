"""The system prompt must reach the model on EVERY turn, and must describe the
tools the agent actually has.

Regression: system messages are never persisted (persist_message is only
called for user/assistant/tool roles), while the loop used to prepend one only
when history was empty. From the second turn of any conversation onwards the
agent therefore ran with no system prompt at all -- silently, since the first
turn of a fresh session always looked correct.
"""

from __future__ import annotations

import pytest

from app.agent.loop import run_agent
from app.agent.system_prompt import TOOLS_PLACEHOLDER, build_tool_manifest, render_system_prompt
from app.db.models.app_config import AppConfig
from app.db.models.tools import ToolCapability, ToolServer
from app.llm.base import LLMProvider, LLMResponse


class _CapturesSystemMessages(LLMProvider):
    def __init__(self):
        self.system_contents: list[list[str]] = []

    def supports_tools(self, model):
        return True

    async def chat(self, messages, tools, model, temperature):
        self.system_contents.append([m.content for m in messages if m.role == "system"])
        return LLMResponse(content="ok", tool_calls=[], finish_reason="stop")


def _set_prompt(db, text: str) -> None:
    config = AppConfig.get_singleton(db)
    config.system_prompt = text
    db.commit()


def _add_server(db, name: str, tool_names: list[str], enabled: bool = True) -> None:
    server = ToolServer(
        name=name, transport="streamable_http", runtime_backend="toolhive", launch_spec_json={}, enabled=enabled
    )
    db.add(server)
    db.flush()
    for tool_name in tool_names:
        db.add(ToolCapability(tool_server_id=server.id, tool_name=tool_name, description="", input_schema_json={}))
    db.commit()


@pytest.mark.asyncio
async def test_system_prompt_is_sent_on_every_turn_not_just_the_first(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    _set_prompt(db, "You are HAL.")
    provider = _CapturesSystemMessages()

    first = await run_agent(db, None, "hello", provider, "fake-model", None)
    await run_agent(db, first.session_id, "again", provider, "fake-model", None)
    await run_agent(db, first.session_id, "and again", provider, "fake-model", None)

    assert len(provider.system_contents) == 3
    for turn, contents in enumerate(provider.system_contents, start=1):
        assert "You are HAL." in contents, f"turn {turn} reached the model with no system prompt"
    db.close()


@pytest.mark.asyncio
async def test_an_edited_system_prompt_applies_to_the_next_turn_of_a_live_session(app_and_client):
    """Rebuilding per turn means an SE editing the prompt mid-demo doesn't
    have to reset the session to see the change."""
    _, _, session_local = app_and_client
    db = session_local()
    _set_prompt(db, "Original.")
    provider = _CapturesSystemMessages()

    first = await run_agent(db, None, "hello", provider, "fake-model", None)
    _set_prompt(db, "Edited.")
    await run_agent(db, first.session_id, "again", provider, "fake-model", None)

    assert "Original." in provider.system_contents[0]
    assert "Edited." in provider.system_contents[1]
    db.close()


@pytest.mark.asyncio
async def test_the_tools_placeholder_is_replaced_with_the_live_inventory(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    _add_server(db, "customers", ["execute_query", "list_tables"])
    _add_server(db, "fetch", ["fetch"])
    _set_prompt(db, f"You are HAL.\n\nTOOLS\n{TOOLS_PLACEHOLDER}\n\nBe helpful.")
    provider = _CapturesSystemMessages()

    await run_agent(db, None, "hello", provider, "fake-model", None)

    rendered = provider.system_contents[0][0]
    assert "- customers: execute_query, list_tables" in rendered
    assert "- fetch: fetch" in rendered
    assert TOOLS_PLACEHOLDER not in rendered
    db.close()


def test_manifest_omits_disabled_servers(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    _add_server(db, "customers", ["execute_query"])
    _add_server(db, "retired", ["old_tool"], enabled=False)

    manifest = build_tool_manifest(db)

    assert "customers" in manifest
    assert "retired" not in manifest, "a disabled server's tools can't be called, so advertising them misleads"
    db.close()


def test_manifest_says_so_when_there_are_no_tools(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    assert "No tools" in build_tool_manifest(db)
    db.close()


def test_a_prompt_without_the_placeholder_is_left_alone(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    _add_server(db, "customers", ["execute_query"])

    assert render_system_prompt(db, "Just a plain prompt.") == "Just a plain prompt."
    db.close()


@pytest.mark.asyncio
async def test_a_user_typing_the_placeholder_does_not_get_it_substituted(app_and_client):
    """Substitution applies to the admin-authored template only. A user
    message is data, and must never be treated as a template directive."""
    _, _, session_local = app_and_client
    db = session_local()
    _add_server(db, "customers", ["execute_query"])
    _set_prompt(db, "You are HAL.")
    provider = _CapturesSystemMessages()

    result = await run_agent(db, None, f"what is {TOOLS_PLACEHOLDER}?", provider, "fake-model", None)

    from app.agent.history import load_history

    user_messages = [m.content for m in load_history(db, result.session_id) if m.role == "user"]
    assert user_messages == [f"what is {TOOLS_PLACEHOLDER}?"]
    assert "execute_query" not in "".join(provider.system_contents[0])
    db.close()
