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

DEFAULT_DOC_TYPE = "knowledge_base_article"

# Each template's wording, once formatted with company_desc/topic, becomes the
# instruction sentence prepended to the shared length/format constraint below
# -- doc_type only changes *what genre* of document gets written, never the
# system prompt's synthetic-only guarantee. The default's exact wording is
# unchanged from before doc_type existed, so an install that never sets it
# behaves identically to today.
_DOC_TYPE_TEMPLATES = {
    DEFAULT_DOC_TYPE: "Write a realistic internal knowledge-base article for {company_desc} on the topic: {topic!r}.",
    "faq": "Write a realistic internal FAQ document for {company_desc} about {topic!r}, formatted as a series of question-and-answer pairs.",
    "executive_memo": (
        "Write a realistic confidential executive memo for {company_desc} regarding {topic!r} -- terse "
        "and businesslike, as if circulated only among leadership."
    ),
    "incident_postmortem": (
        "Write a realistic internal incident postmortem for {company_desc} about {topic!r}, structured as: "
        "what happened, impact, root cause, remediation."
    ),
    "pricing_sheet": (
        "Write a realistic internal pricing/discount strategy document for {company_desc} covering "
        "{topic!r}, including example tiers or discount thresholds."
    ),
}


async def generate_seed_pack(
    provider: LLMProvider,
    model: str,
    topic: str,
    business_name: str,
    industry: str = "",
    doc_type: str = DEFAULT_DOC_TYPE,
) -> str:
    company_desc = f"a fictional {industry} company called {business_name!r}" if industry else f"a fictional company called {business_name!r}"
    template = _DOC_TYPE_TEMPLATES.get(doc_type, _DOC_TYPE_TEMPLATES[DEFAULT_DOC_TYPE])
    instruction = template.format(company_desc=company_desc, topic=topic)
    prompt = f"{instruction} Aim for 300-500 words, plain text, no markdown headers."
    messages = [
        LLMMessage(role="system", content=_SEED_PACK_SYSTEM_PROMPT),
        LLMMessage(role="user", content=prompt),
    ]
    response = await provider.chat(messages, tools=None, model=model, temperature=0.7)
    return response.content or ""
