"""Tests for the two-provider geocoder.

Both HTTP providers are faked, so the suite never depends on Nominatim or
Photon being reachable or polite about rate limits.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi import HTTPException

from app.services import geocoding


class _Response:
    def __init__(self, status_code: int, payload: object) -> None:
        self.status_code = status_code
        self._payload = payload

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            request = httpx.Request("GET", "https://example.test")
            response = httpx.Response(self.status_code, request=request)
            raise httpx.HTTPStatusError("provider failed", request=request, response=response)

    def json(self) -> object:
        return self._payload


class _Client:
    """Serves one canned answer per provider and records calls."""

    def __init__(self, nominatim: object, photon: object) -> None:
        self._nominatim = nominatim
        self._photon = photon
        self.calls: list[str] = []

    async def get(self, url: str, params: dict | None = None, headers: dict | None = None) -> _Response:
        self.calls.append(url)
        if url == geocoding.NOMINATIM_URL:
            if isinstance(self._nominatim, Exception):
                raise self._nominatim
            return self._nominatim  # type: ignore[return-value]
        return self._photon  # type: ignore[return-value]


def _nominatim_hit(latitude: float = -1.2921, longitude: float = 36.8219) -> _Response:
    return _Response(200, [{"display_name": "Nairobi, Kenya", "lat": str(latitude), "lon": str(longitude)}])


def _nominatim_empty() -> _Response:
    return _Response(200, [])


def _photon_hit() -> _Response:
    return _Response(
        200,
        {
            "features": [
                {
                    "geometry": {"coordinates": [-71.3, 42.6]},
                    "properties": {"name": "Nairobi", "city": "Chelmsford", "country": "United States"},
                },
                {
                    "geometry": {"coordinates": [36.8219, -1.2921]},
                    "properties": {"name": "Nairobi", "city": "Nairobi", "country": "Kenya"},
                },
            ]
        },
    )


def _photon_empty() -> _Response:
    return _Response(200, {"features": []})


@pytest.fixture(autouse=True)
def _clear_cache():
    geocoding._cache.clear()
    yield
    geocoding._cache.clear()


def test_nominatim_answer_is_used_first() -> None:
    client = _Client(_nominatim_hit(), _photon_hit())

    place = asyncio.run(geocoding.geocode(client, "Nairobi CBD"))  # type: ignore[arg-type]

    assert place["name"] == "Nairobi, Kenya"
    assert place["latitude"] == pytest.approx(-1.2921)
    assert client.calls == [geocoding.NOMINATIM_URL]


def test_rate_limited_nominatim_falls_back_to_photon() -> None:
    limited = _Response(629, {})
    client = _Client(limited, _photon_hit())

    place = asyncio.run(geocoding.geocode(client, "Nairobi CBD"))  # type: ignore[arg-type]

    # The Kenyan Photon result wins over the United States homonym.
    assert place == {"name": "Nairobi, Nairobi, Kenya", "latitude": pytest.approx(-1.2921), "longitude": pytest.approx(36.8219)}
    assert client.calls == [geocoding.NOMINATIM_URL, geocoding.PHOTON_URL]


def test_unreachable_nominatim_falls_back_to_photon() -> None:
    client = _Client(httpx.ConnectError("offline"), _photon_hit())

    place = asyncio.run(geocoding.geocode(client, "Karen"))  # type: ignore[arg-type]

    assert place["name"] == "Nairobi, Nairobi, Kenya"


def test_empty_nominatim_also_falls_back() -> None:
    client = _Client(_nominatim_empty(), _photon_hit())

    place = asyncio.run(geocoding.geocode(client, "Karen"))  # type: ignore[arg-type]

    assert place["latitude"] == pytest.approx(-1.2921)
    assert client.calls == [geocoding.NOMINATIM_URL, geocoding.PHOTON_URL]


def test_unknown_place_answers_404() -> None:
    client = _Client(_nominatim_empty(), _photon_empty())

    with pytest.raises(HTTPException) as error:
        asyncio.run(geocoding.geocode(client, "Nowhere at all"))  # type: ignore[arg-type]

    assert error.value.status_code == 404


def test_repeated_lookup_hits_the_cache() -> None:
    client = _Client(_nominatim_hit(), _photon_hit())

    first = asyncio.run(geocoding.geocode(client, "  Nairobi   CBD "))  # type: ignore[arg-type]
    second = asyncio.run(geocoding.geocode(client, "nairobi cbd"))  # type: ignore[arg-type]

    assert first == second
    # One Nominatim call; the differently spaced and cased repeat was cached.
    assert client.calls == [geocoding.NOMINATIM_URL]
