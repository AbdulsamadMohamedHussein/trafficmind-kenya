"""Tests for the RAG assistant API endpoints."""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_list_documents_returns_seeded_docs():
    response = client.get("/api/v1/assistant/documents")
    assert response.status_code == 200
    data = response.json()
    assert data["count"] >= 6
    names = {doc["document_name"] for doc in data["documents"]}
    assert "Nairobi Expressway Toll and Lane Rules" in names


def test_ask_returns_grounded_answer():
    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the speed limit on the Nairobi Expressway?"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["question"] == "What is the speed limit on the Nairobi Expressway?"
    assert data["answer"]
    assert data["llm_used"] is False
    assert data["disclaimer"]
    assert data["retrieval_count"] == len(data["sources"])
    # The most relevant source should be the Expressway document.
    top_source = data["sources"][0]
    assert "Expressway" in top_source["document_name"]
    assert top_source["relevance_score"] > 0


def test_ask_rain_returns_defensive_driving_doc():
    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "How should I drive during heavy rain?"},
    )
    assert response.status_code == 200
    data = response.json()
    top_source = data["sources"][0]
    assert "Rain" in top_source["document_name"]


def test_ask_empty_question_rejected():
    response = client.post("/api/v1/assistant/ask", json={"question": ""})
    assert response.status_code == 422


def test_ingest_document():
    response = client.post(
        "/api/v1/assistant/documents",
        json={
            "name": "Test Ingest Document",
            "content": "This is a test document about roundabout rules in Kenya.",
            "source": "Test",
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["document_name"] == "Test Ingest Document"
    assert "id" in data
