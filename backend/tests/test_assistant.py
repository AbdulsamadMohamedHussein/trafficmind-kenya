"""Tests for the RAG assistant API endpoints."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import llm

client = TestClient(app)


@pytest.fixture(autouse=True)
def _no_live_model(monkeypatch: pytest.MonkeyPatch):
    """The suite must never spend a real API key by accident."""
    monkeypatch.setattr(settings, "openai_api_key", "")
    yield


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


def _install_fake_model(monkeypatch: pytest.MonkeyPatch, *, content: str | None = None, error: bool = False) -> dict:
    """Fake the chat completions call and report what the prompt contained."""
    captured: dict = {"payload": None, "headers": None, "url": None}

    class FakeResponse:
        status_code = 200

        def json(self) -> dict:
            return {"choices": [{"message": {"content": content or ""}}]}

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            self.kwargs = kwargs

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def post(self, url: str, json: dict | None = None, headers: dict | None = None) -> FakeResponse:
            captured["url"] = url
            captured["payload"] = json
            captured["headers"] = headers
            if error:
                raise httpx.ConnectError("no route to the model")
            return FakeResponse()

    monkeypatch.setattr(llm.httpx, "AsyncClient", FakeClient)
    return captured


def test_model_answer_is_used_when_a_key_is_configured(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_model", "test-model")
    captured = _install_fake_model(
        monkeypatch, content="The Nairobi Expressway limit is 100 km/h [1]."
    )

    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the speed limit on the Nairobi Expressway?"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["llm_used"] is True
    assert data["model"] == "test-model"
    assert data["answer"] == "The Nairobi Expressway limit is 100 km/h [1]."
    assert data["sources"]
    assert "test-model" in data["disclaimer"]
    # The retrieved documents must be inside the prompt, numbered for citation.
    prompt = captured["payload"]["messages"][1]["content"]
    assert "[1]" in prompt
    assert "Expressway" in prompt
    assert captured["headers"]["Authorization"] == "Bearer test-key"


def test_model_failure_keeps_the_cited_template(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "openai_api_key", "test-key")
    _install_fake_model(monkeypatch, error=True)

    response = client.post(
        "/api/v1/assistant/ask",
        json={"question": "What is the speed limit on the Nairobi Expressway?"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["llm_used"] is False
    assert data["llm_error"]
    assert "knowledge base" in data["answer"]
    assert data["sources"]

