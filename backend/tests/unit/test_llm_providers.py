"""Covers the concrete LLMProvider implementations — previously untested
(0% coverage) since they were only ever exercised by real API calls, which
tests deliberately avoid. Mocks the vendor SDK client's call method (not
network I/O), so these verify OUR request-shaping/response-parsing logic,
not the vendor SDKs themselves."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.llm.anthropic_provider import AnthropicProvider
from app.llm.azure_openai_provider import AzureOpenAIProvider
from app.llm.base import LLMMessage, ToolSpec
from app.llm.gateway_provider import GatewayProvider
from app.llm.openai_provider import OpenAIProvider

# Never sent anywhere — the SDK's HTTP call is mocked out entirely below.
_UNUSED_TEST_KEY = "not-a-real-credential"


def _fake_openai_completion(content="hi", tool_calls=None, finish_reason="stop"):
    payload = {"choices": [{"message": {"content": content}, "finish_reason": finish_reason}]}
    if tool_calls:
        payload["choices"][0]["message"]["tool_calls"] = tool_calls
    return SimpleNamespace(model_dump=lambda: payload)


@pytest.mark.asyncio
async def test_openai_provider_chat_passes_model_and_messages():
    provider = OpenAIProvider(api_key=_UNUSED_TEST_KEY)
    provider._client.chat.completions.create = AsyncMock(return_value=_fake_openai_completion("hello"))

    result = await provider.chat([LLMMessage(role="user", content="hi")], None, "gpt-4o", 0.5)

    assert result.content == "hello"
    _, kwargs = provider._client.chat.completions.create.call_args
    assert kwargs["model"] == "gpt-4o"
    assert kwargs["temperature"] == 0.5
    assert "tools" not in kwargs


@pytest.mark.asyncio
async def test_openai_provider_strips_temperature_for_gpt5():
    provider = OpenAIProvider(api_key=_UNUSED_TEST_KEY)
    provider._client.chat.completions.create = AsyncMock(return_value=_fake_openai_completion("hello"))

    await provider.chat([LLMMessage(role="user", content="hi")], None, "gpt-5", 0.9)

    _, kwargs = provider._client.chat.completions.create.call_args
    assert "temperature" not in kwargs


@pytest.mark.asyncio
async def test_openai_provider_includes_tools_when_provided():
    provider = OpenAIProvider(api_key=_UNUSED_TEST_KEY)
    provider._client.chat.completions.create = AsyncMock(return_value=_fake_openai_completion("hello"))
    tools = [ToolSpec(name="lookup", description="d", input_schema={"type": "object"})]

    await provider.chat([LLMMessage(role="user", content="hi")], tools, "gpt-4o", None)

    _, kwargs = provider._client.chat.completions.create.call_args
    assert kwargs["tools"][0]["function"]["name"] == "lookup"


@pytest.mark.asyncio
async def test_openai_provider_embed_extracts_vectors():
    provider = OpenAIProvider(api_key=_UNUSED_TEST_KEY)
    fake_response = SimpleNamespace(data=[SimpleNamespace(embedding=[0.1, 0.2]), SimpleNamespace(embedding=[0.3, 0.4])])
    provider._client.embeddings.create = AsyncMock(return_value=fake_response)

    vectors = await provider.embed(["a", "b"], "text-embedding-3-small")

    assert vectors == [[0.1, 0.2], [0.3, 0.4]]


@pytest.mark.asyncio
async def test_azure_provider_routes_by_deployment_not_model_name():
    provider = AzureOpenAIProvider(
        api_key="k", endpoint="https://x.openai.azure.com", api_version="2024-06-01", deployment="my-deployment"
    )
    provider._client.chat.completions.create = AsyncMock(return_value=_fake_openai_completion("hi"))

    await provider.chat([LLMMessage(role="user", content="hi")], None, "gpt-4o", None)

    _, kwargs = provider._client.chat.completions.create.call_args
    assert kwargs["model"] == "my-deployment", "Azure routes by deployment name, not the raw model string"


@pytest.mark.asyncio
async def test_gateway_provider_requires_base_url():
    with pytest.raises(ValueError, match="base_url"):
        GatewayProvider(base_url="", api_key="k")


@pytest.mark.asyncio
async def test_gateway_provider_chat_works_like_openai_wire_format():
    provider = GatewayProvider(base_url="http://127.0.0.1:4000", api_key="k")
    provider._client.chat.completions.create = AsyncMock(return_value=_fake_openai_completion("via gateway"))

    result = await provider.chat([LLMMessage(role="user", content="hi")], None, "gpt-4o", None)

    assert result.content == "via gateway"


@pytest.mark.asyncio
async def test_anthropic_provider_separates_system_prompt():
    provider = AnthropicProvider(api_key="fake")
    fake_response = SimpleNamespace(
        content=[SimpleNamespace(type="text", text="hello from claude")],
        model_dump=lambda: {},
    )
    provider._client.messages.create = AsyncMock(return_value=fake_response)

    messages = [LLMMessage(role="system", content="be terse"), LLMMessage(role="user", content="hi")]
    result = await provider.chat(messages, None, "claude-fake", None)

    assert result.content == "hello from claude"
    _, kwargs = provider._client.messages.create.call_args
    assert kwargs["system"] == "be terse"
    assert kwargs["messages"] == [{"role": "user", "content": "hi"}]


@pytest.mark.asyncio
async def test_anthropic_provider_maps_tool_use_blocks_to_tool_calls():
    provider = AnthropicProvider(api_key="fake")
    fake_response = SimpleNamespace(
        content=[SimpleNamespace(type="tool_use", id="t1", name="lookup", input={"q": "x"})],
        model_dump=lambda: {},
    )
    provider._client.messages.create = AsyncMock(return_value=fake_response)

    result = await provider.chat([LLMMessage(role="user", content="hi")], None, "claude-fake", None)

    assert result.finish_reason == "tool_calls"
    assert result.tool_calls[0].name == "lookup"
    assert result.tool_calls[0].arguments == {"q": "x"}
