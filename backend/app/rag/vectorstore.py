"""Vector store abstraction — kept behind an interface (rather than calling
Chroma directly from ingest.py) so swapping the backing store later doesn't
touch ingestion/retrieval logic. Chroma is the only implementation for now,
matching the old app, but embeddings are always computed by us via
`LLMProvider.embed()` and passed in explicitly (never Chroma's own default
embedding function) so the embedding model is the same one configured in
the LLM admin tab, not a hidden second dependency.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.config import get_settings


@dataclass
class VectorHit:
    id: str
    document: str
    metadata: dict[str, Any]
    score: float  # lower is closer -- cosine distance (1 - cosine_similarity) for the Chroma implementation


class VectorStore(ABC):
    @abstractmethod
    def add(
        self, ids: list[str], documents: list[str], embeddings: list[list[float]], metadatas: list[dict]
    ) -> None: ...

    @abstractmethod
    def query(self, query_embedding: list[float], top_k: int) -> list[VectorHit]: ...

    @abstractmethod
    def delete(self, ids: list[str]) -> None: ...

    @abstractmethod
    def delete_by_metadata(self, key: str, value: Any) -> None: ...

    @abstractmethod
    def clear_all(self) -> None: ...


class ChromaVectorStore(VectorStore):
    def __init__(self, persist_dir: str, collection_name: str = "agentic_demo"):
        import chromadb

        self._client = chromadb.PersistentClient(path=persist_dir)
        # Cosine space (not Chroma's default raw L2) so distances are a
        # bounded, comparable ~[0, 2] range -- a similarity score (1 -
        # distance) is what the admin Security tab's relevance-gate
        # threshold is expressed in. Only takes effect for a collection
        # created fresh; an existing collection keeps whatever space it was
        # created with until cleared (clear_all() deletes + recreates it).
        self._collection = self._client.get_or_create_collection(
            name=collection_name, metadata={"hnsw:space": "cosine"}
        )

    def add(self, ids, documents, embeddings, metadatas) -> None:
        self._collection.add(ids=ids, documents=documents, embeddings=embeddings, metadatas=metadatas)

    def query(self, query_embedding: list[float], top_k: int) -> list[VectorHit]:
        result = self._collection.query(query_embeddings=[query_embedding], n_results=top_k)
        hits: list[VectorHit] = []
        ids = result.get("ids", [[]])[0]
        docs = result.get("documents", [[]])[0]
        metas = result.get("metadatas", [[]])[0]
        dists = result.get("distances", [[]])[0]
        for i in range(len(ids)):
            hits.append(VectorHit(id=ids[i], document=docs[i], metadata=metas[i] or {}, score=dists[i]))
        return hits

    def delete(self, ids: list[str]) -> None:
        if ids:
            self._collection.delete(ids=ids)

    def delete_by_metadata(self, key: str, value: Any) -> None:
        self._collection.delete(where={key: value})

    def clear_all(self) -> None:
        # Chroma has no single "truncate" call; drop and recreate the collection.
        name = self._collection.name
        self._client.delete_collection(name=name)
        self._collection = self._client.get_or_create_collection(name=name)


@lru_cache
def get_vector_store() -> VectorStore:
    """Process-wide singleton — ChromaDB's PersistentClient owns a file
    lock on its persist directory, so this avoids opening it repeatedly."""
    settings = get_settings()
    persist_dir = str(Path(settings.data_dir) / "chroma")
    Path(persist_dir).mkdir(parents=True, exist_ok=True)
    return ChromaVectorStore(persist_dir=persist_dir)
