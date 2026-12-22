"""Tests for the TomTom incident endpoint.

The provider call is faked, so the suite never touches the network and never
depends on what Nairobi traffic happens to look like while it runs.
"""

from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api import traffic
from app.core.config import settings
from app.main import app

client = TestClient(app)


@pytest.fixture(autouse=True)
def _clean_state():
    traffic._incident_cache.clear()
    yield
    traffic._incident_cache.clear()


def _incident(
    icon: int,
    delay: int,
    coordinates: list[list[float]],
    *,
    magnitude: int = 0,
    description: str = "Queuing traffic",
    from_road: str = "Mombasa Road",
    to_road: str = "Nyayo Stadium",
) -> dict:
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": coordinates},
        "properties": {
            "iconCategory": icon,
            "magnitudeOfDelay": magnitude,
            "events": [{"description": description, "code": 108, "iconCategory": icon}],
            "from": from_road,
            "to": to_road,
            "length": 361.6,
            "delay": delay,
            "roadNumbers": ["A104"],
        },
    }


def _install_fake_client(monkeypatch: pytest.MonkeyPatch, incidents: list[dict], *, error: bool = False) -> dict:
    captured: dict = {"calls": 0, "params": []}

    class FakeResponse:
        def raise_for_status(self) -> None:
            if error:
                raise httpx.HTTPError("provider down")

        def json(self) -> dict:
            return {"incidents": incidents}

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            self.kwargs = kwargs

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def get(self, url: str, params: dict | None = None) -> FakeResponse:
            captured["calls"] += 1
            captured["url"] = url
            captured["params"].append(params or {})
            return FakeResponse()

    monkeypatch.setattr(traffic.httpx, "AsyncClient", FakeClient)
    return captured


def test_missing_key_answers_503(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "")

    response = client.post("/api/v1/traffic/incidents", json={})

    assert response.status_code == 503
    assert "TOMTOM_API_KEY" in response.json()["detail"]


def test_city_mode_counts_incidents_by_group(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(
        monkeypatch,
        [
            _incident(6, 180, [[36.82, -1.29], [36.83, -1.30]], magnitude=3),
            _incident(8, 0, [[36.70, -1.26]], description="Roadworks"),
            _incident(9, 0, [[36.90, -1.20]], description="Road closed"),
        ],
    )

    response = client.post("/api/v1/traffic/incidents", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "city"
    assert body["total_in_area"] == 3
    assert body["counts"] == {
        "accident": 0,
        "jam": 1,
        "roadworks": 1,
        "lane_closed": 0,
        "closure": 1,
        "other": 0,
    }
    # The jam is the most severe, so it leads the list.
    assert body["incidents"][0]["category"] == "Queuing traffic"
    assert body["incidents"][0]["delay_minutes"] == 3


def test_route_mode_keeps_only_incidents_near_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(
        monkeypatch,
        [
            _incident(6, 120, [[36.8210, -1.2910]], magnitude=2),
            _incident(9, 0, [[36.9000, -1.4000]], description="Road closed"),
        ],
    )

    response = client.post(
        "/api/v1/traffic/incidents",
        json={"coordinates": [[36.8200, -1.2900], [36.8300, -1.3000]], "radius_m": 400},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["mode"] == "route"
    assert body["total_in_area"] == 2
    assert body["matched"] == 1
    only = body["incidents"][0]
    assert only["category"] == "Queuing traffic"
    assert only["distance_m"] < 400
    assert only["from"] == "Mombasa Road"
    assert only["latitude"] == pytest.approx(-1.291)
    assert "magnitude_code" not in only


def test_incident_without_geometry_is_dropped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(monkeypatch, [{"properties": {"iconCategory": 6}, "geometry": {"type": "LineString", "coordinates": []}}])

    response = client.post("/api/v1/traffic/incidents", json={})

    assert response.status_code == 200
    assert response.json()["total_in_area"] == 0
    assert response.json()["incidents"] == []


def test_undefined_severity_does_not_outrank_a_major_jam(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(
        monkeypatch,
        [
            _incident(8, 0, [[36.8210, -1.2910]], magnitude=4, description="Roadworks"),
            _incident(6, 240, [[36.8210, -1.2910]], magnitude=3),
        ],
    )

    response = client.post(
        "/api/v1/traffic/incidents",
        json={"coordinates": [[36.8200, -1.2900], [36.8300, -1.3000]]},
    )

    assert response.status_code == 200
    assert response.json()["incidents"][0]["category"] == "Queuing traffic"


def test_route_point_outside_the_world_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(monkeypatch, [])

    response = client.post(
        "/api/v1/traffic/incidents",
        json={"coordinates": [[36.82, -95.0]]},
    )

    assert response.status_code == 422
    assert "outside the world" in response.json()["detail"]


def test_repeated_requests_use_the_cached_box(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    captured = _install_fake_client(monkeypatch, [_incident(6, 60, [[36.82, -1.29]])])

    first = client.post("/api/v1/traffic/incidents", json={})
    second = client.post("/api/v1/traffic/incidents", json={})

    assert first.status_code == 200
    assert second.status_code == 200
    assert captured["calls"] == 1


def test_provider_failure_answers_502(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _install_fake_client(monkeypatch, [], error=True)

    response = client.post("/api/v1/traffic/incidents", json={})

    assert response.status_code == 502
    assert "incidents" in response.json()["detail"]
