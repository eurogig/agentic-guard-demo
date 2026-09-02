"""Curated embedding-model whitelists, mirroring model_catalog.py's pattern
for the chat model combobox. Deliberately no `anthropic` entry -- it has
no embeddings API at all (see LLMProvider.embed()'s docstring), so the
frontend hides the embedding-model field entirely for that provider rather
than offering a choice that would just fail at ingestion time.

`azure_openai` gets the same list as `openai`: Azure OpenAI can host
embedding deployments of the same underlying model family, with the same
deployment-name-vs-model-name caveat the chat model field already carries.
"""

from __future__ import annotations

STATIC_EMBEDDING_MODEL_CATALOG: dict[str, list[str]] = {
    "openai": ["text-embedding-3-small", "text-embedding-3-large", "text-embedding-ada-002"],
    "azure_openai": ["text-embedding-3-small", "text-embedding-3-large", "text-embedding-ada-002"],
}
