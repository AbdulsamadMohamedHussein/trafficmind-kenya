"""Tests for the live traffic flow endpoint.

The TomTom call and the database lookup are both faked, so the suite never
touches the network or the real road_segments table.
"""

from __future__ import annotations

import time

import httpx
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


# --- whole-network traffic tiles -------------------------------------------

PNG_BYTES = b"\x89PNG\r\n\x1a\nfake-traffic-tile"


@pytest.fixture(autouse=True)
def _clear_tile_cache():
    traffic._tile_cache.clear()
    yield
    traffic._tile_cache.clear()


def _install_fake_tile_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    content: bytes = PNG_BYTES,
    error: Exception | None = None,
    fail_times: int | None = None,
    status_error: int | None = None,
) -> dict:
    captured: dict = {"urls": [], "params": []}

    class FakeResponse:
        def __init__(self, status_code: int = 200) -> None:
            self.content = content
            self.status_code = status_code

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise httpx.HTTPStatusError(
                    "provider rejected the request",
                    request=httpx.Request("GET", "https://example.test/tile.png"),
                    response=self,
                )

    class FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            captured["client_kwargs"] = kwargs

        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *exc_info) -> bool:
            return False

        async def get(self, url: str, params: dict | None = None) -> FakeResponse:
            captured["urls"].append(url)
            captured["params"].append(params or {})
            if status_error is not None:
                return FakeResponse(status_error)
            if error is not None and (fail_times is None or len(captured["urls"]) <= fail_times):
                raise error
            return FakeResponse()

    monkeypatch.setattr(traffic.httpx, "AsyncClient", FakeClient)
    return captured


def _skip_backoff(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the waits instead of actually waiting them out."""
    delays: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        delays.append(seconds)

    monkeypatch.setattr(traffic.asyncio, "sleep", fake_sleep)
    return delays


def test_traffic_tile_needs_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "")

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 503
    assert "TOMTOM_API_KEY" in response.json()["detail"]


def test_traffic_tile_is_proxied_and_reused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    captured = _install_fake_tile_client(monkeypatch)

    first = client.get("/api/v1/traffic/tiles/12/2415/2268.png")
    second = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert first.status_code == 200
    assert first.headers["content-type"] == "image/png"
    assert first.content == PNG_BYTES
    assert second.content == PNG_BYTES
    # The second request is served from the cache, so the provider is asked once.
    assert len(captured["urls"]) == 1
    assert "/tile/flow/relative0/12/2415/2268.png" in captured["urls"][0]
    assert captured["params"][0]["key"] == "test-key"
    assert captured["client_kwargs"]["trust_env"] is False


def test_traffic_tile_rejects_impossible_coordinates(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")

    assert client.get("/api/v1/traffic/tiles/19/1/1.png").status_code == 422
    assert client.get("/api/v1/traffic/tiles/4/99/1.png").status_code == 422


def test_traffic_tile_reports_a_provider_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _skip_backoff(monkeypatch)
    captured = _install_fake_tile_client(monkeypatch, error=httpx.HTTPError("provider down"))

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 502
    assert "could not serve" in response.json()["detail"]
    # Every attempt was spent before giving up.
    assert len(captured["urls"]) == traffic.TILE_MAX_ATTEMPTS


def test_traffic_tile_recovers_from_a_transient_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """One blip should not leave a hole in the overlay."""
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    delays = _skip_backoff(monkeypatch)
    captured = _install_fake_tile_client(
        monkeypatch, error=httpx.ConnectError("temporary"), fail_times=1
    )

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 200
    assert response.content == PNG_BYTES
    assert len(captured["urls"]) == 2
    assert len(delays) == 1


def test_traffic_tile_backoff_grows_between_attempts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Repeated failures must wait longer each time, not hammer the provider."""
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    delays = _skip_backoff(monkeypatch)
    _install_fake_tile_client(monkeypatch, error=httpx.ConnectError("temporary"))

    client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert len(delays) == traffic.TILE_MAX_ATTEMPTS - 1
    assert delays[1] > delays[0]


def test_traffic_tile_does_not_retry_a_rejected_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refused key is permanent, so retrying only wastes quota."""
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _skip_backoff(monkeypatch)
    captured = _install_fake_tile_client(monkeypatch, status_error=403)

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 502
    assert len(captured["urls"]) == 1


def test_traffic_tile_serves_a_stale_copy_when_the_provider_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An older tile is better than a gap, as long as it is marked as stale."""
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _skip_backoff(monkeypatch)
    _install_fake_tile_client(monkeypatch, error=httpx.HTTPError("provider down"))
    # Older than the fresh window but inside the fallback window.
    stale_bytes = b"stale-tile-bytes"
    traffic._tile_cache[(12, 2415, 2268)] = (
        time.monotonic() - (traffic.TILE_CACHE_TTL_SECONDS + 60),
        stale_bytes,
    )

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 200
    assert response.content == stale_bytes
    assert response.headers["X-Tile-State"] == "stale"
    assert f"max-age={traffic.TILE_STALE_MAX_AGE_SECONDS}" in response.headers["Cache-Control"]


def test_traffic_tile_drops_a_copy_that_is_too_old_to_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Past the fallback window the proxy tells the truth and fails."""
    monkeypatch.setattr(settings, "tomtom_api_key", "test-key")
    _skip_backoff(monkeypatch)
    _install_fake_tile_client(monkeypatch, error=httpx.HTTPError("provider down"))
    traffic._tile_cache[(12, 2415, 2268)] = (
        time.monotonic() - (traffic.TILE_STALE_SERVE_SECONDS + 30),
        b"ancient",
    )

    response = client.get("/api/v1/traffic/tiles/12/2415/2268.png")

    assert response.status_code == 502
