"""Tests for the Photon-backed address search endpoint.

The HTTP call is faked so the suite never depends on the public Photon service.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import places
from app.main import app

client = TestClient(app)


def _feature(name: str, city: str, country: str, latitude: float, longitude: float) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
        "properties": {"name": name, "city": city, "country": country},
    }


def _install_fake_client(monkeypatch: pytest.MonkeyPatch, payload: dict) -> dict:
    """Replace httpx.AsyncClient with a stub returning *payload*; capture params."""
    captured: dict = {}

    class FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return payload

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            captured["client_kwargs"] = kwargs

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> FakeResponse:
            captured["url"] = url
            captured["params"] = params
            captured["headers"] = headers
            return FakeResponse()

    monkeypatch.setattr(places.httpx, "AsyncClient", FakeClient)
    return captured


def test_returns_only_kenyan_results(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "features": [
            _feature("Westlands", "Nairobi", "Kenya", -1.2465, 36.7860),
            _feature("Westlands", "Chelmsford", "United States", 42.6, -71.3),
        ]
    }
    _install_fake_client(monkeypatch, payload)

    response = client.get("/api/v1/places/autocomplete", params={"q": "westlands"})

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["results"][0] == {
        "label": "Westlands, Nairobi, Kenya",
        "name": "Westlands",
        "city": "Nairobi",
        "country": "Kenya",
        "latitude": -1.2465,
        "longitude": 36.7860,
    }
    assert body["source"] == "Photon (OpenStreetMap)"


def test_duplicate_labels_are_collapsed(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "features": [
            _feature("Westlands", "Nairobi", "Kenya", -1.2465, 36.7860),
            _feature("Westlands", "Nairobi", "Kenya", -1.2470, 36.7865),
            _feature("Westlands office park", "Nairobi", "Kenya", -1.2560, 36.7990),
        ]
    }
    _install_fake_client(monkeypatch, payload)

    response = client.get("/api/v1/places/autocomplete", params={"q": "westlands"})

    labels = [item["label"] for item in response.json()["results"]]
    assert labels == ["Westlands, Nairobi, Kenya", "Westlands office park, Nairobi, Kenya"]


def test_features_without_coordinates_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {
        "features": [
            {"properties": {"name": "Broken", "city": "Nairobi", "country": "Kenya"}, "geometry": None},
            _feature("Westlands", "Nairobi", "Kenya", -1.2465, 36.7860),
        ]
    }
    _install_fake_client(monkeypatch, payload)

    response = client.get("/api/v1/places/autocomplete", params={"q": "westlands"})

    assert [item["label"] for item in response.json()["results"]] == ["Westlands, Nairobi, Kenya"]


def test_request_is_biased_to_nairobi_and_bypasses_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    captured = _install_fake_client(monkeypatch, {"features": []})

    client.get("/api/v1/places/autocomplete", params={"q": "westlands", "limit": 4})

    assert captured["url"] == places.PHOTON_URL
    assert captured["params"]["q"] == "westlands"
    assert captured["params"]["limit"] == 4
    assert captured["params"]["lang"] == "en"
    assert captured["params"]["lat"] == pytest.approx(-1.2921)
    assert captured["params"]["lon"] == pytest.approx(36.8219)
    assert "TrafficMindKenya" in captured["headers"]["User-Agent"]
    # A local HTTP(S)_PROXY must not intercept this public API call.
    assert captured["client_kwargs"]["trust_env"] is False


def test_provider_failure_returns_502(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailingClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self) -> "FailingClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def get(self, *args, **kwargs):
            raise httpx.ConnectError("provider unreachable")

    monkeypatch.setattr(places.httpx, "AsyncClient", FailingClient)

    response = client.get("/api/v1/places/autocomplete", params={"q": "westlands"})

    assert response.status_code == 502
    assert "Address search provider error" in response.json()["detail"]


def test_empty_query_is_rejected() -> None:
    response = client.get("/api/v1/places/autocomplete", params={"q": ""})

    assert response.status_code == 422


def test_single_character_query_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    """Suggestions must appear from the first letter typed."""
    payload = {"features": [_feature("Ngara", "Nairobi", "Kenya", -1.2740, 36.8290)]}
    captured = _install_fake_client(monkeypatch, payload)

    response = client.get("/api/v1/places/autocomplete", params={"q": "n"})

    assert response.status_code == 200
    assert captured["params"]["q"] == "n"
    assert response.json()["count"] == 1
