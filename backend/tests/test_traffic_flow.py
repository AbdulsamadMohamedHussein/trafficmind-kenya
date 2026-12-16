"""Tests for the live traffic flow endpoint.

The TomTom call and the database lookup are both faked, so the suite never
touches the network or the real road_segments table.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.api import traffic
from app.api import status as status_module
from app.core.config import settings
from app.database import get_db
from app.main import app
from app.services.tomtom import TomTomFlowError, classify_congestion

client = TestClient(app)


class _FakeResult:
    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows

    def mappings(self) -> "_FakeResult":
        return self

    def all(self) -> list[dict]:
        return self._rows


class _FakeSession:
    """Just enough session for one midpoint query."""

    def __init__(self, rows: list[dict]) -> None:
        self._rows = rows
        self.ids: list[int] | None = None

    def execute(self, _statement, params: dict) -> _FakeResult:
        self.ids = list(params["ids"])
        return _FakeResult(self._rows)


def _use_rows(rows: list[dict]) -> _FakeSession:
    session = _FakeSession(rows)
    app.dependency_overrides[get_db] = lambda: session
    return session


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def _install_fake_client(monkeypatch: pytest.MonkeyPatch, payloads: dict[str, dict]) -> dict:
    """Return canned TomTom payloads keyed by the requested point."""
    captured: dict = {"points": []}

    class FakeResponse:
        def __init__(self, body: dict) -> None:
            self._body = body

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._body

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            captured["client_kwargs"] = kwargs

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def get(self, url: str, params: dict | None = None) -> FakeResponse:
            captured["url"] = url
            captured["params"] = params
            point = (params or {}).get("point", "")
            captured["points"].append(point)
            return FakeResponse(payloads.get(point.split(",")[0], {"flowSegmentData": {}}))

    monkeypatch.setattr(traffic.httpx, "AsyncClient", FakeClient)
    return captured


def _flow(current: int, free: int) -> dict:
    return {"flowSegmentData": {"currentSpeed": current, "freeFlowSpeed": free, "confidence": 0.9, "roadClosure": False}}


def test_classify_congestion_bands() -> None:
    assert classify_congestion(0, 100) == "heavy"
    assert classify_congestion(39.9, 100) == "heavy"
    assert classify_congestion(40, 100) == "moderate"
    assert classify_congestion(59.9, 100) == "moderate"
    assert classify_congestion(60, 100) == "light"
    assert classify_congestion(79.9, 100) == "light"
    assert classify_congestion(80, 100) == "free_flow"
    assert classify_congestion(100, 100) == "free_flow"


def test_zero_free_flow_speed_is_rejected() -> None:
    with pytest.raises(TomTomFlowError):
        classify_congestion(10, 0)


def test_missing_key_answers_503_and_colours_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "")
    _use_rows([{"id": 1, "road_name": "Mombasa Road", "latitude": -1.33, "longitude": 36.85}])

    response = client.get("/api/v1/traffic/flow", params={"segment_ids": "1"})

    assert response.status_code == 503
    assert "TOMTOM_API_KEY" in response.json()["detail"]


def test_live_flow_is_parsed_and_banded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    session = _use_rows(
        [
            {"id": 7, "road_name": "Mombasa Road", "latitude": -1.33, "longitude": 36.85},
            {"id": 9, "road_name": "Uhuru Highway", "latitude": -1.29, "longitude": 36.82},
        ]
    )
    captured = _install_fake_client(
        monkeypatch,
        {"-1.330000": _flow(8, 80), "-1.290000": _flow(70, 80)},
    )

    response = client.get("/api/v1/traffic/flow", params={"segment_ids": "7, 9"})

    assert response.status_code == 200
    body = response.json()
    assert body["is_live_traffic"] is True
    assert body["provider"] == "TomTom"
    assert session.ids == [7, 9]
    by_road = {segment["road_name"]: segment for segment in body["segments"]}
    assert by_road["Mombasa Road"]["congestion"] == "heavy"
    assert by_road["Mombasa Road"]["current_speed_kmh"] == 8
    assert by_road["Uhuru Highway"]["congestion"] == "free_flow"
    assert by_road["Uhuru Highway"]["free_flow_speed_kmh"] == 80
    assert captured["params"]["unit"] == "KMPH"
    # A local proxy must not intercept the provider call.
    assert captured["client_kwargs"]["trust_env"] is False


def test_unusable_provider_reading_is_not_guessed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _use_rows([{"id": 7, "road_name": "Mombasa Road", "latitude": -1.33, "longitude": 36.85}])
    _install_fake_client(monkeypatch, {})  # provider answers without speeds

    response = client.get("/api/v1/traffic/flow", params={"segment_ids": "7"})

    assert response.status_code == 502
    assert "no usable readings" in response.json()["detail"]


def test_unknown_segments_answer_404(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _use_rows([])

    response = client.get("/api/v1/traffic/flow", params={"segment_ids": "999999"})

    assert response.status_code == 404


def test_empty_and_invalid_ids_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")

    assert client.get("/api/v1/traffic/flow", params={"segment_ids": ""}).status_code == 422
    assert client.get("/api/v1/traffic/flow", params={"segment_ids": "abc"}).status_code == 422
    many = ",".join(str(index) for index in range(1, 17))
    assert client.get("/api/v1/traffic/flow", params={"segment_ids": many}).status_code == 422


def test_status_reports_the_configured_flow_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    monkeypatch.setattr(status_module, "google_routes_configured", lambda: False)

    body = client.get("/api/v1/traffic/status").json()

    assert body["connected"] is True
    assert body["provider"] == "TomTom"
    assert "observed speeds" in body["message"]


def test_status_does_not_claim_a_provider_without_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "")

    body = client.get("/api/v1/traffic/status").json()

    assert body["connected"] is False
    assert body["provider"] is None
    assert "TOMTOM_API_KEY" in body["message"]
