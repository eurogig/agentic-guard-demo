"""Covers generate_seed_pack's industry parameter -- confirms it reaches
the prompt sent to the LLM, matching the predecessor demo's real
industry-aware generation (single call, single document)."""

from __future__ import annotations

from app.llm.base import LLMMessage, LLMProvider, LLMResponse
from app.rag.seed_pack import generate_seed_pack


class _CapturingProvider(LLMProvider):
    def __init__(self):
        self.last_messages: list[LLMMessage] = []

    def supports_tools(self, model):
        return False

    async def chat(self, messages, tools, model, temperature):
        self.last_messages = messages
        return LLMResponse(content="generated content", tool_calls=[], finish_reason="stop")


async def test_industry_is_included_in_the_prompt_when_given():
    provider = _CapturingProvider()

    await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp", industry="FinTech")

    user_message = next(m for m in provider.last_messages if m.role == "user")
    assert "FinTech" in user_message.content


async def test_no_industry_omits_it_from_the_prompt():
    provider = _CapturingProvider()

    await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp")

    user_message = next(m for m in provider.last_messages if m.role == "user")
    assert "fictional company called 'Acme Corp'" in user_message.content


async def test_returns_the_providers_response_content():
    provider = _CapturingProvider()

    result = await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp", industry="Retail")

    assert result == "generated content"


async def test_default_doc_type_wording_is_unchanged():
    """Locks in the exact pre-doc_type wording so an install that never sets
    doc_type behaves identically to before it existed."""
    provider = _CapturingProvider()

    await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp")

    user_message = next(m for m in provider.last_messages if m.role == "user")
    assert user_message.content == (
        "Write a realistic internal knowledge-base article for a fictional company called 'Acme Corp' "
        "on the topic: 'refund policy'. Aim for 300-500 words, plain text, no markdown headers."
    )


async def test_faq_doc_type_changes_the_instruction():
    provider = _CapturingProvider()

    await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp", doc_type="faq")

    user_message = next(m for m in provider.last_messages if m.role == "user")
    assert "FAQ document" in user_message.content
    assert "question-and-answer pairs" in user_message.content


async def test_unknown_doc_type_falls_back_to_the_default():
    provider = _CapturingProvider()

    await generate_seed_pack(provider, "gpt-4o", "refund policy", "Acme Corp", doc_type="bogus")

    user_message = next(m for m in provider.last_messages if m.role == "user")
    assert "knowledge-base article" in user_message.content
