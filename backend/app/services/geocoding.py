from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "TrafficMindKenya/0.1 development project"


async def geocode(client: httpx.AsyncClient, query: str) -> dict[str, Any]:
    """Resolve a free-text Kenyan location with Nominatim (interim geocoder)."""
    response = await client.get(
        NOMINATIM_URL,
        params={"q": query, "format": "jsonv2", "limit": 1, "countrycodes": "ke"},
        headers={"User-Agent": USER_AGENT},
    )
    if response.status_code == 429:
        raise HTTPException(status_code=429, detail="Location search rate limit reached. Please wait and try again.")
    response.raise_for_status()
    items = response.json()
    if not items:
        raise HTTPException(status_code=404, detail=f"No Kenyan location found for: {query}")
    item = items[0]
    return {
        "name": item["display_name"],
        "latitude": float(item["lat"]),
        "longitude": float(item["lon"]),
    }
