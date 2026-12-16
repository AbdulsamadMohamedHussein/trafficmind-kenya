"""Resolve free-text Kenyan places to coordinates.

Two keyless providers are tried in order: Nominatim, then Photon. Public
Nominatim instances rate limit aggressively, and a journey search should not
fail because one provider is busy. Successful lookups are cached briefly so
repeated searches do not hammer either service.
"""

from __future__ import annotations

import time
from typing import Any

import httpx
from fastapi import HTTPException

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
PHOTON_URL = "https://photon.komoot.io/api"
USER_AGENT = "TrafficMindKenya/0.1 development project"

# Photon is biased towards Nairobi so Kenyan places win over foreign homonyms.
NAIROBI_LATITUDE = -1.2921
NAIROBI_LONGITUDE = 36.8219
PHOTON_LIMIT = 5

CACHE_TTL_SECONDS = 600.0

_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def _cache_key(query: str) -> str:
    return " ".join(query.split()).casefold()


def _cached(key: str) -> dict[str, Any] | None:
    entry = _cache.get(key)
    if entry is None:
        return None
    stored_at, place = entry
    if time.monotonic() - stored_at > CACHE_TTL_SECONDS:
        _cache.pop(key, None)
        return None
    return dict(place)


async def _nominatim(client: httpx.AsyncClient, query: str) -> dict[str, Any] | None:
    response = await client.get(
        NOMINATIM_URL,
        params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "ke"},
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    items = response.json()
    if not items:
        return None
    item = items[0]
    return {
        "name": item["display_name"],
        "latitude": float(item["lat"]),
        "longitude": float(item["lon"]),
    }


async def _photon(client: httpx.AsyncClient, query: str) -> dict[str, Any] | None:
    response = await client.get(
        PHOTON_URL,
        params={
            "q": query,
            "limit": PHOTON_LIMIT,
            "lang": "en",
            "lat": NAIROBI_LATITUDE,
            "lon": NAIROBI_LONGITUDE,
        },
        headers={"User-Agent": USER_AGENT},
    )
    response.raise_for_status()
    for feature in response.json().get("features", []):
        properties = feature.get("properties") or {}
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        if properties.get("country") != "Kenya" or len(coordinates) != 2:
            continue
        label = ", ".join(
            str(part)
            for part in (properties.get("name"), properties.get("city"), properties.get("country"))
            if part
        )
        return {
            "name": label or query,
            "latitude": float(coordinates[1]),
            "longitude": float(coordinates[0]),
        }
    return None


async def geocode(client: httpx.AsyncClient, query: str) -> dict[str, Any]:
    """Resolve a Kenyan place, falling back to Photon and a short-lived cache."""
    key = _cache_key(query)
    cached = _cached(key)
    if cached is not None:
        return cached

    try:
        place = await _nominatim(client, query)
    except httpx.HTTPError:
        # A busy or rate limiting Nominatim must not block the journey.
        place = None
    if place is None:
        place = await _photon(client, query)
    if place is None:
        raise HTTPException(status_code=404, detail=f"No Kenyan location found for: {query}")

    _cache[key] = (time.monotonic(), place)
    return dict(place)
