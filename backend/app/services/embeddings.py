"""TF-IDF embedding service for the knowledge base.

Uses scikit-learn's TfidfVectorizer to produce fixed-size dense embeddings.
No external model downloads are required, so this works offline. When a
proper embedding model (e.g. sentence-transformers) is available, it can be
plugged in behind the same ``TfidfEmbeddingService`` interface.
"""

from __future__ import annotations

import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

EMBEDDING_DIM = 512
_TOKEN_RE = re.compile(r"(?u)\b[a-zA-Z][a-zA-Z]+\b")

# A small hand-rolled suffix-stripper. It is intentionally conservative: it
# only removes the most common English inflectional suffixes so that "rain",
# "rains" and "raining" share a stem, without mangling short words.
_SUFFIXES = ("ingly", "edly", "ness", "ment", "tion", "able", "ible", "ing", "ed", "ly", "er", "est", "es", "s")

_STOP_WORDS = frozenset({
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for", "of", "with", "by", "from",
    "is", "are", "was", "were", "be", "been", "being", "have", "has", "had", "do", "does", "did",
    "will", "would", "shall", "should", "can", "could", "may", "might", "must",
    "this", "that", "these", "those", "it", "its", "they", "them", "their", "we", "our", "you", "your",
    "what", "which", "who", "whom", "how", "when", "where", "why",
    "not", "no", "nor", "so", "if", "then", "than", "as", "into", "out", "up", "down",
    "over", "under", "again", "further", "here", "there", "all", "any", "both", "each", "few",
    "more", "most", "other", "some", "such", "only", "own", "same", "too", "very", "just", "also",
})


def _stem(token: str) -> str:
    token = token.lower()
    for suffix in _SUFFIXES:
        if len(token) > len(suffix) + 2 and token.endswith(suffix):
            token = token[: -len(suffix)]
            break
    # Turn a trailing "y" into nothing for adjectives like "rainy" -> "rain",
    # but only when the word is long enough to avoid clobbering "by"/"my".
    if len(token) > 4 and token.endswith("y"):
        token = token[:-1]
    return token


def _analyze(text: str) -> list[str]:
    return [stem for token in _TOKEN_RE.findall(text) if (stem := _stem(token)) not in _STOP_WORDS]


class TfidfEmbeddingService:
    """Produce TF-IDF embeddings and compute cosine similarity.

    The vectorizer is fit on the full corpus so that document and query
    embeddings share the same vocabulary. Embeddings are dense arrays of
    length :data:`EMBEDDING_DIM`, suitable for storage as JSONB.
    """

    def __init__(self, max_features: int = EMBEDDING_DIM) -> None:
        self.max_features = max_features
        self._vectorizer: TfidfVectorizer | None = None

    def fit(self, texts: list[str]) -> None:
        # When analyzer is callable, sklearn ignores stop_words and ngram_range,
        # so we handle stop-word filtering inside _analyze and rely on the
        # custom tokenizer for unigram features.
        self._vectorizer = TfidfVectorizer(
            max_features=self.max_features,
            sublinear_tf=True,
            analyzer=_analyze,
        )
        if texts:
            self._vectorizer.fit(texts)

    @property
    def is_fitted(self) -> bool:
        return self._vectorizer is not None

    def embed(self, texts: list[str]) -> np.ndarray:
        """Return a (n_texts, EMBEDDING_DIM) dense array of embeddings."""
        if self._vectorizer is None:
            raise RuntimeError("Vectorizer has not been fit. Call fit() first.")
        sparse = self._vectorizer.transform(texts)
        dense = sparse.toarray().astype(np.float32)
        # Pad with zeros if vocabulary is smaller than max_features.
        if dense.shape[1] < self.max_features:
            padded = np.zeros((dense.shape[0], self.max_features), dtype=np.float32)
            padded[:, : dense.shape[1]] = dense
            return padded
        return dense

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0].tolist()

    @staticmethod
    def cosine_similarity(query_vec: np.ndarray, matrix: np.ndarray) -> np.ndarray:
        """Return cosine similarity between a query vector and each row of matrix."""
        if matrix.size == 0:
            return np.array([])
        query_norm = np.linalg.norm(query_vec)
        matrix_norms = np.linalg.norm(matrix, axis=1)
        if query_norm == 0:
            return np.zeros(matrix.shape[0])
        with np.errstate(divide="ignore", invalid="ignore"):
            scores = matrix.dot(query_vec) / (matrix_norms * query_norm)
        # Guard against division by zero for zero vectors.
        scores = np.where(matrix_norms == 0, 0.0, scores)
        return scores
