from __future__ import annotations

from app.rag.ingest import chunk_text


def test_empty_text_produces_no_chunks():
    assert chunk_text("") == []
    assert chunk_text("   ") == []


def test_short_text_is_a_single_chunk():
    text = "word " * 50
    chunks = chunk_text(text, chunk_size=220, overlap=40)
    assert len(chunks) == 1


def test_long_text_is_split_with_overlap():
    words = [f"w{i}" for i in range(500)]
    text = " ".join(words)
    chunks = chunk_text(text, chunk_size=100, overlap=20)
    assert len(chunks) > 1
    # consecutive chunks should share some overlapping words
    first_words = chunks[0].split()
    second_words = chunks[1].split()
    assert set(first_words[-20:]) & set(second_words[:20])


def test_no_chunk_exceeds_requested_size():
    text = " ".join(f"w{i}" for i in range(1000))
    chunks = chunk_text(text, chunk_size=150, overlap=30)
    for c in chunks:
        assert len(c.split()) <= 150
