"""Tests for the journey planning endpoints."""

import asyncio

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


async def _osrm(client, points):
    return _route(client, points[0], points[-1])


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


class _FakeOsrmResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {
            "code": "Ok",
            "routes": [
                {
                    "distance": 1200.0,
                    "duration": 90.0,
                    "geometry": {"type": "LineString", "coordinates": [[36.8219, -1.2921]]},
                    "legs": [
                        {
                            "steps": [
                                {"name": "Kimathi Street", "maneuver": {"type": "depart", "modifier": None}, "distance": 120.0},
                                {"name": "A8", "maneuver": {"type": "turn", "modifier": "left"}, "distance": 900.0},
                                {"name": "", "maneuver": {"type": "arrive", "modifier": "left"}, "distance": 0.0},
                            ]
                        }
                    ],
                }
            ],
        }


class _FakeOsrmClient:
    def __init__(self) -> None:
        self.url = ""
        self.params: dict = {}

    async def __aenter__(self) -> "_FakeOsrmClient":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False

    async def get(self, _url: str, params: dict | None = None) -> _FakeOsrmResponse:
        self.url = _url
        self.params = params or {}
        return _FakeOsrmResponse()


def test_osrm_steps_are_flattened_and_capped():
    """The preview passes OSRM's maneuvers through as a compact step list."""
    osrm_client = _FakeOsrmClient()
    start = {"latitude": -1.2921, "longitude": 36.8219}
    destination = {"latitude": -1.3, "longitude": 36.83}

    routes = asyncio.run(journeys._osrm_routes(osrm_client, [start, destination]))

    assert osrm_client.params["steps"] == "true"
    steps = routes[0]["steps"]
    assert [step["maneuver"] for step in steps] == ["depart", "turn", "arrive"]
    assert steps[1]["name"] == "A8"
    assert steps[1]["modifier"] == "left"
    assert steps[1]["distance_m"] == 900.0


def test_osrm_steps_are_capped_for_long_routes():
    long_leg = {
        "steps": [
            {"name": f"Road {index}", "maneuver": {"type": "continue", "modifier": None}, "distance": 10.0}
            for index in range(journeys.MAX_ROUTE_STEPS + 20)
        ]
    }

    steps = journeys._osrm_steps({"legs": [long_leg]})

    assert len(steps) == journeys.MAX_ROUTE_STEPS


def test_waypoints_are_geocoded_in_driving_order(client, monkeypatch):
    """Stops sit between origin and destination, in the order the driver typed them."""
    geocoded: list[str] = []
    routed: list[list[dict]] = []

    async def fake_geocode(client, query):
        geocoded.append(query)
        # Each place gets a distinct coordinate so the order is testable.
        return {"name": query, "latitude": -1.2 - len(geocoded) / 100, "longitude": 36.8}

    async def fake_routes(client, points):
        routed.append(points)
        return _route(None, None, None)

    monkeypatch.setattr(journeys, "geocode", fake_geocode)
    monkeypatch.setattr(journeys, "_osrm_routes", fake_routes)
    monkeypatch.setattr(journeys, "google_routes_configured", lambda: False)
    monkeypatch.setattr(journeys.asyncio, "sleep", _no_sleep)

    response = client.post(
        "/api/v1/routes/preview",
        json={
            "origin": "Nairobi CBD",
            "destination": "Karen, Nairobi",
            "waypoints": ["Westlands, Nairobi", "Kibera, Nairobi"],
        },
    )

    assert response.status_code == 200
    assert geocoded == ["Nairobi CBD", "Westlands, Nairobi", "Kibera, Nairobi", "Karen, Nairobi"]
    assert [point["name"] for point in routed[0]] == geocoded


async def _no_sleep(_seconds: float) -> None:
    """Nominatim spacing is not worth waiting for inside a test."""


def test_waypoints_are_capped_at_three(client):
    """An unbounded list would turn one preview into an unbounded geocoding run."""
    response = client.post(
        "/api/v1/routes/preview",
        json={
            "origin": "Nairobi CBD",
            "destination": "Karen, Nairobi",
            "waypoints": ["A", "B", "C", "D"],
        },
    )

    assert response.status_code == 422
