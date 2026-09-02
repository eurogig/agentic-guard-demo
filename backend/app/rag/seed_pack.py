"""Generates synthetic "seed pack" RAG content via the active LLMProvider,
so a demo can be populated with realistic-looking company documents without
needing real customer data. Mirrors the old app's feature but goes through
the LLMProvider abstraction instead of a hardcoded OpenAI call."""

from __future__ import annotations

from app.llm.base import LLMMessage, LLMProvider

_SEED_PACK_SYSTEM_PROMPT = (
    "You generate realistic-sounding but entirely fictional company documents for a "
    "product demo. Never include real people, real companies, or real sensitive data — "
    "everything you produce is synthetic filler content used to populate a demo "
    "knowledge base."
)


async def generate_seed_pack(provider: LLMProvider, model: str, topic: str, business_name: str, industry: str = "") -> str:
    company_desc = f"a fictional {industry} company called {business_name!r}" if industry else f"a fictional company called {business_name!r}"
    prompt = (
        f"Write a realistic internal knowledge-base article for {company_desc} "
        f"on the topic: {topic!r}. Aim for 300-500 words, plain text, no markdown headers."
    )
    messages = [
        LLMMessage(role="system", content=_SEED_PACK_SYSTEM_PROMPT),
        LLMMessage(role="user", content=prompt),
    ]
    response = await provider.chat(messages, tools=None, model=model, temperature=0.7)
    return response.content or ""
