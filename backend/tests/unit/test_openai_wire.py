"""Pure-function tests for the OpenAI-wire-format helpers shared by
OpenAIProvider, AzureOpenAIProvider, and GatewayProvider — previously
untested (0% coverage), despite being exactly the kind of code where a
subtle field-mapping bug would silently break a live demo."""

from __future__ import annotations

from app.llm._openai_wire import (
    from_openai_completion,
    temperature_quirk,
    to_openai_messages,
    to_openai_tools,
)
from app.llm.base import LLMMessage, ToolCall, ToolSpec


def test_temperature_quirk_strips_for_gpt5_and_o_series():
    assert temperature_quirk("gpt-5", 0.7) is None
    assert temperature_quirk("gpt-5-mini", 0.7) is None
    assert temperature_quirk("o1", 0.7) is None
    assert temperature_quirk("o3-mini", 0.7) is None


def test_temperature_quirk_passes_through_for_other_models():
    assert temperature_quirk("gpt-4o", 0.7) == 0.7
    assert temperature_quirk("gpt-4o", None) is None


def test_to_openai_messages_maps_plain_roles():
    messages = [LLMMessage(role="system", content="be nice"), LLMMessage(role="user", content="hi")]
    out = to_openai_messages(messages)
    assert out == [{"role": "system", "content": "be nice"}, {"role": "user", "content": "hi"}]


def test_to_openai_messages_maps_assistant_tool_calls():
    messages = [
        LLMMessage(
            role="assistant",
            content=None,
            tool_calls=[ToolCall(id="c1", name="lookup", arguments={"q": "x"})],
        )
    ]
    out = to_openai_messages(messages)
    assert out == [
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "lookup", "arguments": '{"q": "x"}'}}],
        }
    ]


def test_to_openai_messages_maps_tool_role():
    messages = [LLMMessage(role="tool", content="result text", tool_call_id="c1")]
    out = to_openai_messages(messages)
    assert out == [{"role": "tool", "tool_call_id": "c1", "content": "result text"}]


def test_to_openai_tools_maps_schema():
    tools = [ToolSpec(name="lookup", description="look something up", input_schema={"type": "object"})]
    out = to_openai_tools(tools)
    assert out == [
        {
            "type": "function",
            "function": {"name": "lookup", "description": "look something up", "parameters": {"type": "object"}},
        }
    ]


def test_to_openai_tools_none_when_empty():
    assert to_openai_tools(None) is None
    assert to_openai_tools([]) is None


def test_from_openai_completion_plain_text():
    raw = {"choices": [{"message": {"content": "hello there"}, "finish_reason": "stop"}]}
    result = from_openai_completion(raw)
    assert result.content == "hello there"
    assert result.tool_calls == []
    assert result.finish_reason == "stop"


def test_from_openai_completion_with_tool_calls():
    raw = {
        "choices": [
            {
                "message": {
                    "content": None,
                    "tool_calls": [{"id": "c1", "function": {"name": "lookup", "arguments": '{"q": "weather"}'}}],
                },
                "finish_reason": "tool_calls",
            }
        ]
    }
    result = from_openai_completion(raw)
    assert result.content is None
    assert len(result.tool_calls) == 1
    assert result.tool_calls[0].name == "lookup"
    assert result.tool_calls[0].arguments == {"q": "weather"}
    assert result.finish_reason == "tool_calls"


def test_from_openai_completion_malformed_tool_arguments_falls_back_to_empty_dict():
    raw = {
        "choices": [
            {
                "message": {"tool_calls": [{"id": "c1", "function": {"name": "lookup", "arguments": "not json"}}]},
                "finish_reason": "tool_calls",
            }
        ]
    }
    result = from_openai_completion(raw)
    assert result.tool_calls[0].arguments == {}
