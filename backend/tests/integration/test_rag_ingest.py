"""Covers the path-traversal fix (stored_filename is always server-generated,
never the client-supplied name) and the end-to-end ingest -> embed -> store
-> retrieve round trip, using a real ChromaVectorStore against a tmp dir
(no mocking needed — it's already a local dependency) and a fake embedding
provider (no network calls)."""

from __future__ import annotations

import pytest

from app.llm.base import LLMProvider, LLMResponse
from app.rag.ingest import ingest_bytes, query_context
from app.rag.vectorstore import ChromaVectorStore


class _FakeEmbeddingProvider(LLMProvider):
    """Deterministic fake: embeds text by hashing words into a small fixed
    vector, so semantically similar fake docs land near each other without
    needing a real embeddings API."""

    def supports_tools(self, model):
        return True

    async def chat(self, messages, tools, model, temperature):
        return LLMResponse(content="unused", tool_calls=[], finish_reason="stop")

    async def embed(self, texts, model):
        return [self._fake_vector(t) for t in texts]

    @staticmethod
    def _fake_vector(text: str) -> list[float]:
        vec = [0.0] * 16
        for word in text.lower().split():
            vec[hash(word) % 16] += 1.0
        return vec


@pytest.mark.asyncio
async def test_upload_never_uses_client_filename_as_a_path(app_and_client, tmp_path, monkeypatch):
    from app import config as config_module

    _, _, session_local = app_and_client
    db = session_local()

    # Point the app's data_dir at a temp dir so uploads land somewhere we can inspect.
    settings = config_module.get_settings()
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))

    store = ChromaVectorStore(persist_dir=str(tmp_path / "chroma"))
    provider = _FakeEmbeddingProvider()

    malicious_name = "../../../etc/evil.txt"
    source = await ingest_bytes(
        db,
        provider,
        "fake-embed-model",
        source_name="evil upload",
        original_filename=malicious_name,
        content=b"just some ordinary text content for testing chunking and embeddings",
        source_type="uploaded",
        vector_store=store,
    )

    assert source.original_filename == malicious_name  # kept only for display
    assert source.stored_filename is not None
    assert ".." not in source.stored_filename
    assert "/" not in source.stored_filename

    stored_path = tmp_path / "uploads" / source.stored_filename
    assert stored_path.exists()
    # Must land inside uploads/, never escape it via the malicious filename.
    assert stored_path.resolve().parent == (tmp_path / "uploads").resolve()
    db.close()


def test_chroma_collection_is_created_with_cosine_space(tmp_path):
    """The relevance-gate threshold (Security tab) is expressed as a
    similarity percentage -- only meaningful if the collection uses cosine
    distance (bounded ~[0,2]) rather than Chroma's default raw L2 (unbounded,
    scale depends on the embedding model)."""
    store = ChromaVectorStore(persist_dir=str(tmp_path / "chroma"))
    assert store._collection.metadata is not None
    assert store._collection.metadata.get("hnsw:space") == "cosine"


@pytest.mark.asyncio
async def test_ingest_then_query_returns_relevant_context(app_and_client, tmp_path):
    _, _, session_local = app_and_client
    db = session_local()
    store = ChromaVectorStore(persist_dir=str(tmp_path / "chroma"))
    provider = _FakeEmbeddingProvider()

    await ingest_bytes(
        db,
        provider,
        "fake-embed-model",
        source_name="refund policy",
        original_filename="refund-policy.txt",
        content=b"Our refund policy allows returns within thirty days of purchase for a full refund.",
        source_type="uploaded",
        vector_store=store,
    )
    await ingest_bytes(
        db,
        provider,
        "fake-embed-model",
        source_name="office locations",
        original_filename="offices.txt",
        content=b"Our offices are located in London Paris and Tel Aviv with regional support teams.",
        source_type="uploaded",
        vector_store=store,
    )

    context = await query_context(provider, "fake-embed-model", "refund policy purchase", vector_store=store)
    assert context is not None
    assert "refund" in context.lower()
    db.close()
