"""Knowledge base ingestion and retrieval.

Documents are stored in the ``knowledge_documents`` table. Embeddings are
produced by :class:`~app.services.embeddings.TfidfEmbeddingService` and stored
in both the JSONB ``embedding`` column (for portability) and the native
pgvector ``embedding_vector`` column (for fast cosine similarity search).

Retrieval prefers the native pgvector ``<=>`` operator when the database has
the ``vector`` extension available, and falls back to an in-memory numpy
cosine-similarity scan otherwise.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models import KnowledgeDocument
from app.services.embeddings import TfidfEmbeddingService


@dataclass
class RetrievedDocument:
    id: int
    document_name: str
    document_source: str | None
    publication_date: date | None
    content: str
    score: float


class KnowledgeService:
    """Ingest and retrieve knowledge documents using TF-IDF similarity."""

    def __init__(self) -> None:
        self._embedder = TfidfEmbeddingService()
        # Cache: map of document id -> embedding vector.
        self._cache: dict[int, np.ndarray] = {}
        self._dirty = True
        self._pgvector_available: bool | None = None

    def _load_corpus(self, session: Session) -> list[KnowledgeDocument]:
        return session.execute(select(KnowledgeDocument)).scalars().all()

    def _ensure_fitted(self, session: Session) -> tuple[list[KnowledgeDocument], np.ndarray]:
        docs = self._load_corpus(session)
        if not docs:
            return [], np.zeros((0, self._embedder.max_features), dtype=np.float32)
        contents = [doc.document_content for doc in docs]
        self._embedder.fit(contents)
        matrix = self._embedder.embed(contents)
        self._cache = {doc.id: matrix[i] for i, doc in enumerate(docs)}
        self._dirty = False
        return docs, matrix

    def _check_pgvector(self, session: Session) -> bool:
        if self._pgvector_available is not None:
            return self._pgvector_available
        try:
            session.execute(text("SELECT 1 FROM pg_extension WHERE extname = 'vector'")).scalar()
            self._pgvector_available = True
        except Exception:
            self._pgvector_available = False
        return self._pgvector_available

    def ingest(
        self,
        session: Session,
        name: str,
        content: str,
        source: str | None = None,
        publication_date: date | None = None,
    ) -> KnowledgeDocument:
        """Insert a document and cache its embedding."""
        doc = KnowledgeDocument(
            document_name=name,
            document_content=content,
            document_source=source,
            publication_date=publication_date,
        )
        session.add(doc)
        session.flush()
        # Fit on the full corpus (including this document) and store the embedding.
        docs = self._load_corpus(session)
        contents = [d.document_content for d in docs]
        self._embedder.fit(contents)
        embedding = self._embedder.embed_one(content)
        doc.embedding = embedding
        if self._check_pgvector(session):
            doc.embedding_vector = embedding
        self._dirty = True
        session.commit()
        return doc

    def _search_pgvector(self, session: Session, query: str, top_k: int) -> list[RetrievedDocument]:
        """Use the native pgvector cosine distance operator for retrieval."""
        # Fit embedder on the current corpus so the query shares the vocabulary.
        docs = self._load_corpus(session)
        if not docs:
            return []
        contents = [doc.document_content for doc in docs]
        self._embedder.fit(contents)
        query_vec = self._embedder.embed_one(query)

        rows = session.execute(
            select(KnowledgeDocument)
            .where(KnowledgeDocument.embedding_vector.is_not(None))
            .order_by(KnowledgeDocument.embedding_vector.cosine_distance(query_vec))
            .limit(top_k)
        ).scalars().all()

        results: list[RetrievedDocument] = []
        for doc in rows:
            # cosine_distance = 1 - cosine_similarity; convert back to similarity.
            doc_vec = np.array(doc.embedding, dtype=np.float32) if doc.embedding else None
            if doc_vec is not None:
                score = float(
                    self._embedder.cosine_similarity(
                        np.array(query_vec, dtype=np.float32), doc_vec.reshape(1, -1)
                    )[0]
                )
            else:
                score = 0.0
            if score <= 0:
                continue
            results.append(
                RetrievedDocument(
                    id=doc.id,
                    document_name=doc.document_name,
                    document_source=doc.document_source,
                    publication_date=doc.publication_date,
                    content=doc.document_content,
                    score=score,
                )
            )
        return results

    def search(self, session: Session, query: str, top_k: int = 5) -> list[RetrievedDocument]:
        """Return the top-K documents most similar to the query."""
        if self._check_pgvector(session):
            try:
                return self._search_pgvector(session, query, top_k)
            except Exception:
                # Fall back to in-memory search if pgvector query fails.
                self._pgvector_available = False
        docs, matrix = self._ensure_fitted(session)
        if not docs:
            return []
        query_vec = self._embedder.embed_one(query)
        scores = self._embedder.cosine_similarity(np.array(query_vec, dtype=np.float32), matrix)
        ranked = np.argsort(scores)[::-1][:top_k]
        results: list[RetrievedDocument] = []
        for idx in ranked:
            doc = docs[idx]
            score = float(scores[idx])
            if score <= 0:
                continue
            results.append(
                RetrievedDocument(
                    id=doc.id,
                    document_name=doc.document_name,
                    document_source=doc.document_source,
                    publication_date=doc.publication_date,
                    content=doc.document_content,
                    score=score,
                )
            )
        return results

    def count(self, session: Session) -> int:
        return len(session.execute(select(KnowledgeDocument.id)).scalars().all())
