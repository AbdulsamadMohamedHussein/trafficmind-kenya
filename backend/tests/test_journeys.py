"""Tests for the journey planning endpoints."""

import pytest
from fastapi.testclient import TestClient

from app.api import journeys
from app.main import app


@pytest.fixture
def client() -> TestClient:
    return TestClient(app)


def _route(_client, _start, _destination):
    return [
        {
            "name": "",
            "distance_m": 1200.0,
            "duration_s": 90.0,
            "geometry": {"type": "LineString", "coordinates": [[36.8219, -1.2921], [36.83, -1.3]]},
        }
    ]


async def _osrm(client, start, destination):
    return _route(client, start, destination)


def test_live_coordinates_replace_the_geocoded_origin(client, monkeypatch):
    """A moving vehicle supplies its position, so the origin is not geocoded."""
    geocoded: list[str] = []

    async def fake_geocode(client, query):
        geocoded.append(query)
        return {"name": query, "latitude": -1.25, "longitude": 36.8}

    monkeypatch.setattr(journeys, "geocode", fake_geocode)
    monkeypatch.setattr(journeys, "_osrm_routes", _osrm)
    monkeypatch.setattr(journeys, "google_routes_configured", lambda: False)

    response = client.post(
        "/api/v1/routes/preview",
        json={
            "origin": "Ignored because a position is supplied",
            "destination": "Westlands, Nairobi",
            "origin_coordinates": {"latitude": -1.3119, "longitude": 36.8524},
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["origin"]["name"] == "Current location"
    assert data["origin"]["latitude"] == pytest.approx(-1.3119)
    assert data["origin"]["longitude"] == pytest.approx(36.8524)
    assert geocoded == ["Westlands, Nairobi"]
    assert data["routes"]


def test_live_coordinates_must_be_in_range(client):
    response = client.post(
        "/api/v1/routes/preview",
        json={
            "origin": "Nairobi CBD",
            "destination": "Westlands, Nairobi",
            "origin_coordinates": {"latitude": -91.0, "longitude": 36.8},
        },
    )
    assert response.status_code == 422
