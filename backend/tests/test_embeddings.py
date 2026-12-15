"""Tests for the TF-IDF embedding service."""

import numpy as np
import pytest

from app.services.embeddings import TfidfEmbeddingService, _stem


def test_stem_merges_inflected_forms():
    # "rain", "rains", "raining" should share a stem.
    stems = {_stem("rain"), _stem("rains"), _stem("raining"), _stem("rainy")}
    assert len(stems) == 1


def test_stem_preserves_short_words():
    assert _stem("car") == "car"
    assert _stem("bus") == "bus"  # too short to strip 's'


def test_cosine_similarity_identical_vectors():
    service = TfidfEmbeddingService()
    vec = np.array([1.0, 2.0, 3.0], dtype=np.float32)
    matrix = np.array([[1.0, 2.0, 3.0], [0.0, 0.0, 0.0]], dtype=np.float32)
    scores = service.cosine_similarity(vec, matrix)
    assert scores[0] == pytest.approx(1.0)
    assert scores[1] == 0.0


def test_embed_returns_correct_dimension():
    service = TfidfEmbeddingService(max_features=64)
    service.fit(["speed limit on the expressway", "defensive driving in rain"])
    embedded = service.embed(["speed limit"])
    assert embedded.shape == (1, 64)


def test_similar_texts_score_higher_than_dissimilar():
    service = TfidfEmbeddingService()
    docs = [
        "The Nairobi Expressway has a speed limit of 80 km per hour.",
        "Seat belts must be worn by all vehicle occupants.",
    ]
    service.fit(docs)
    matrix = service.embed(docs)
    query = service.embed_one("What is the speed limit on the Expressway?")
    scores = service.cosine_similarity(np.array(query, dtype=np.float32), matrix)
    # The expressway document should be more similar than the seat belt document.
    assert scores[0] > scores[1]


def test_embed_one_raises_before_fit():
    service = TfidfEmbeddingService()
    with pytest.raises(RuntimeError):
        service.embed_one("hello")
