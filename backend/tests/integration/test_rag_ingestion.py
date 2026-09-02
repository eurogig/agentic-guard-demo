"""Covers the type-aware chunking added to RAG ingestion: CSV row-by-row,
real paragraph-block chunking for txt/md/pdf (replacing the old flat
word-window for every type), and ingest_bytes's end-to-end orchestration
with a fake provider/vector store (no real network calls, no real Chroma
persistence)."""

from __future__ import annotations

import json

from app.llm.base import LLMProvider, LLMResponse
from app.rag.ingest import (
    _chunk_csv_rows,
    _chunk_paragraph_blocks,
    chunk_text,
    combine_context,
    ingest_bytes,
    query_context,
    structured_facts,
)
from app.rag.vectorstore import VectorHit, VectorStore


class _FakeEmbeddingProvider(LLMProvider):
    def supports_tools(self, model):
        return False

    async def chat(self, messages, tools, model, temperature):
        return LLMResponse(content="unused", tool_calls=[], finish_reason="stop")

    async def embed(self, texts, model):
        return [[0.0, 0.0] for _ in texts]


class _FakeVectorStore(VectorStore):
    def __init__(self):
        self.added: list[dict] = []
        self.deleted_metadata: list[tuple[str, object]] = []
        self.cleared = False

    def add(self, ids, documents, embeddings, metadatas):
        self.added.append({"ids": ids, "documents": documents, "embeddings": embeddings, "metadatas": metadatas})

    def query(self, query_embedding, top_k):
        return []

    def delete(self, ids):
        pass

    def delete_by_metadata(self, key, value):
        self.deleted_metadata.append((key, value))

    def clear_all(self):
        self.cleared = True


class _ScoredHitsVectorStore(VectorStore):
    """Returns a fixed, caller-supplied set of hits regardless of the query
    embedding -- for exercising query_context's min_similarity filtering
    without a real Chroma index."""

    def __init__(self, hits: list[VectorHit]):
        self._hits = hits

    def add(self, ids, documents, embeddings, metadatas):
        raise NotImplementedError

    def query(self, query_embedding, top_k):
        return self._hits[:top_k]

    def delete(self, ids):
        raise NotImplementedError

    def delete_by_metadata(self, key, value):
        raise NotImplementedError

    def clear_all(self):
        raise NotImplementedError


def _hit(id_: str, score: float) -> VectorHit:
    return VectorHit(id=id_, document=f"document for {id_}", metadata={}, score=score)


async def test_query_context_with_no_threshold_returns_everything_regardless_of_score():
    # today's default: no min_similarity means the raw top-k always comes
    # back, however distant -- this is the behavior RAG_DESIGN.md documents
    # as the intentional default.
    store = _ScoredHitsVectorStore([_hit("a", 0.05), _hit("b", 1.9)])
    context = await query_context(_FakeEmbeddingProvider(), "fake-embed-model", "irrelevant query", vector_store=store)
    assert context is not None
    assert "document for a" in context
    assert "document for b" in context


async def test_query_context_min_similarity_drops_hits_below_threshold():
    # cosine distance 0.05 -> similarity 0.95 (kept), distance 0.9 -> similarity 0.1 (dropped at 0.5)
    store = _ScoredHitsVectorStore([_hit("a", 0.05), _hit("b", 0.9)])
    context = await query_context(
        _FakeEmbeddingProvider(), "fake-embed-model", "some query", vector_store=store, min_similarity=0.5
    )
    assert context is not None
    assert "document for a" in context
    assert "document for b" not in context


async def test_query_context_min_similarity_returns_none_when_everything_is_below_threshold():
    store = _ScoredHitsVectorStore([_hit("a", 1.5), _hit("b", 1.9)])
    context = await query_context(
        _FakeEmbeddingProvider(), "fake-embed-model", "some query", vector_store=store, min_similarity=0.5
    )
    assert context is None


def test_chunk_paragraph_blocks_packs_short_paragraphs_together():
    text = "\n\n".join([f"Paragraph {i}. " + "word " * 20 for i in range(10)])
    chunks = _chunk_paragraph_blocks(text, target_words=100)
    # ~200 words across 10 short paragraphs packed to ~100 words/chunk ->
    # roughly 2-3 chunks, not 10 (one per paragraph) and not 1 (everything).
    assert 1 < len(chunks) < 10


def test_chunk_paragraph_blocks_falls_back_to_word_window_for_an_oversized_paragraph():
    huge_paragraph = "word " * 500  # one paragraph, no blank lines, far over target
    chunks = _chunk_paragraph_blocks(huge_paragraph, target_words=100)
    assert len(chunks) > 1
    # Must match what chunk_text would produce for the same oversized text,
    # since that's the documented fallback -- not a silently different algorithm.
    assert chunks == chunk_text(huge_paragraph, 100, 40)


def test_chunk_paragraph_blocks_empty_text_returns_no_chunks():
    assert _chunk_paragraph_blocks("   \n\n  ") == []


def test_chunk_csv_rows_one_chunk_per_row(tmp_path):
    csv_path = tmp_path / "customers.csv"
    csv_path.write_text("name,email\nAcme Corp,acme@example.com\nWidget Inc,widget@example.com\n")

    chunks, row_count, columns = _chunk_csv_rows(csv_path)

    assert len(chunks) == 2
    assert chunks[0] == "Row 1: name: Acme Corp | email: acme@example.com"
    assert chunks[1] == "Row 2: name: Widget Inc | email: widget@example.com"
    assert row_count == 2
    assert columns == ["name", "email"]


def test_chunk_csv_rows_strips_bom(tmp_path):
    csv_path = tmp_path / "with_bom.csv"
    csv_path.write_bytes("﻿name,value\nfoo,1\n".encode("utf-8"))

    chunks, row_count, columns = _chunk_csv_rows(csv_path)

    assert len(chunks) == 1
    assert chunks[0] == "Row 1: name: foo | value: 1"  # "name" must not be corrupted into "﻿name"
    assert row_count == 1
    assert columns == ["name", "value"]


def test_chunk_csv_rows_truncates_past_max_rows(tmp_path):
    csv_path = tmp_path / "big.csv"
    lines = ["id"] + [str(i) for i in range(10)]
    csv_path.write_text("\n".join(lines) + "\n")

    chunks, row_count, columns = _chunk_csv_rows(csv_path, max_rows=3)

    # chunks are truncated to the cap, but row_count reflects the true total
    # -- an aggregate question about the dataset must never undercount just
    # because retrieval-chunk generation was capped for cost/perf reasons.
    assert len(chunks) == 3
    assert row_count == 10
    assert columns == ["id"]


async def test_ingest_bytes_csv_produces_one_chunk_per_row(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _FakeEmbeddingProvider()
    vector_store = _FakeVectorStore()

    source = await ingest_bytes(
        db,
        provider,
        "fake-embedding-model",
        source_name="customers.csv",
        original_filename="customers.csv",
        content=b"name,email\nAcme Corp,acme@example.com\nWidget Inc,widget@example.com\n",
        source_type="uploaded",
        vector_store=vector_store,
    )

    assert source.chunks_count == 2
    assert source.content_type == "csv"
    assert source.scan_status == "clean"
    assert source.row_count == 2
    assert json.loads(source.columns_json) == ["name", "email"]
    assert len(vector_store.added) == 1
    assert vector_store.added[0]["documents"][0].startswith("Row 1:")
    db.close()


async def test_ingest_bytes_txt_uses_paragraph_block_chunking(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _FakeEmbeddingProvider()
    vector_store = _FakeVectorStore()
    text = "\n\n".join([f"Paragraph {i} with some words." for i in range(5)])

    source = await ingest_bytes(
        db,
        provider,
        "fake-embedding-model",
        source_name="notes.txt",
        original_filename="notes.txt",
        content=text.encode("utf-8"),
        source_type="uploaded",
        vector_store=vector_store,
    )

    assert source.content_type == "txt"
    assert source.chunks_count >= 1
    assert source.row_count is None
    db.close()


async def test_ingest_bytes_generated_content_is_always_txt(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _FakeEmbeddingProvider()
    vector_store = _FakeVectorStore()

    source = await ingest_bytes(
        db,
        provider,
        "fake-embedding-model",
        source_name="a.topic.with.dots",  # must not misfire Path().suffix
        original_filename=None,
        content=b"Some generated content.",
        source_type="generated",
        vector_store=vector_store,
    )

    assert source.content_type == "txt"
    db.close()


async def test_structured_facts_returns_none_with_no_csv_sources(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _FakeEmbeddingProvider()
    vector_store = _FakeVectorStore()
    await ingest_bytes(
        db,
        provider,
        "fake-embedding-model",
        source_name="notes.txt",
        original_filename="notes.txt",
        content=b"Just some prose, no rows here.",
        source_type="uploaded",
        vector_store=vector_store,
    )

    assert structured_facts(db) is None
    db.close()


async def test_structured_facts_summarizes_csv_row_counts_and_columns(app_and_client):
    _, _, session_local = app_and_client
    db = session_local()
    provider = _FakeEmbeddingProvider()
    vector_store = _FakeVectorStore()
    await ingest_bytes(
        db,
        provider,
        "fake-embedding-model",
        source_name="customers.csv",
        original_filename="customers.csv",
        content=b"name,email\nAcme Corp,acme@example.com\nWidget Inc,widget@example.com\n",
        source_type="uploaded",
        vector_store=vector_store,
    )

    facts = structured_facts(db)

    assert facts is not None
    assert "customers.csv: 2 rows (columns: name, email)" in facts
    db.close()


def test_combine_context_prefers_neither_when_both_absent():
    assert combine_context(None, None) is None


def test_combine_context_falls_back_to_whichever_side_is_present():
    assert combine_context("facts", None) == "facts"
    assert combine_context(None, "semantic") == "semantic"


def test_combine_context_merges_both_with_facts_first():
    combined = combine_context("facts", "semantic")
    assert combined == "facts\n\nsemantic"
