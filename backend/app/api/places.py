"""Address search backed by Photon (OpenStreetMap).

Google Places is not used here because it requires a billing account. Photon is
a free, keyless geocoder built on OpenStreetMap data, which suits this project's
zero-cost constraint. Results are restricted to Kenya and biased towards Nairobi.

Photon is operated by Komoot as a public service. The endpoint is server-side so
a single polite User-Agent is sent, and the client debounces input before calling.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Query

router = APIRouter(tags=["places"])

PHOTON_URL = "https://photon.komoot.io/api/"
USER_AGENT = "TrafficMindKenya/0.1 (student project; OpenStreetMap-based address search)"
# Bias results towards Nairobi so Kenyan places rank above global matches.
NAIROBI_BIAS = {"lat": -1.2921, "lon": 36.8219}


def _build_label(properties: dict[str, Any]) -> str:
    """Compose a human-readable label, skipping empty and duplicate parts."""
    parts = [
        properties.get("name"),
        properties.get("street"),
        properties.get("city") or properties.get("county"),
        properties.get("country"),
    ]
    label_parts: list[str] = []
    for part in parts:
        if part and part not in label_parts:
            label_parts.append(part)
    return ", ".join(label_parts)


@router.get("/places/autocomplete")
async def places_autocomplete(
    q: str = Query(
        min_length=1,
        max_length=120,
        description="Partial address or place name; a single character already returns suggestions",
    ),
    limit: int = Query(default=5, ge=1, le=10),
) -> dict[str, Any]:
    """Return Kenyan place suggestions for a partial address."""
    params = {"q": q, "limit": limit, "lang": "en", **NAIROBI_BIAS}
    try:
        # trust_env=False so a locally configured HTTP(S)_PROXY does not
        # intercept this public API call.
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            response = await client.get(PHOTON_URL, params=params, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"Address search provider error: {exc or type(exc).__name__}"
        ) from exc

    results: list[dict[str, Any]] = []
    seen: set[str] = set()

    for feature in payload.get("features", []):
        properties = feature.get("properties") or {}
        if properties.get("country") != "Kenya":
            continue
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coordinates) != 2:
            continue
        label = _build_label(properties)
        # Photon returns several OSM objects that resolve to the same readable
        # label (suburb, ward, node). Keep only the best-ranked one per label.
        if not label or label in seen:
            continue
        seen.add(label)
        results.append(
            {
                "label": label,
                "name": properties.get("name") or label,
                "city": properties.get("city") or properties.get("county"),
                "country": properties.get("country"),
                "latitude": coordinates[1],
                "longitude": coordinates[0],
            }
        )

    return {
        "query": q,
        "count": len(results),
        "results": results,
        "source": "Photon (OpenStreetMap)",
    }
