"""Live traffic flow readings from the TomTom Flow Segment Data API.

TrafficMind never invents congestion. Road colours on the map come from this
provider, and only when ``TOMTOM_API_KEY`` is configured; otherwise the caller
gets an explicit "not configured" answer instead of made-up red or green.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import settings

FLOW_SEGMENT_URL = (
    "https://api.tomtom.com/traffic/services/{version}/flowSegmentData/absolute/10/json"
)

# Share of free-flow speed that is still available to a driver.
HEAVY_BELOW = 0.4
MODERATE_BELOW = 0.6
LIGHT_BELOW = 0.8


class TomTomNotConfigured(RuntimeError):
    """Raised when no TomTom API key is available."""


class TomTomFlowError(RuntimeError):
    """Raised when a provider answer cannot be turned into a real reading."""


def tomtom_configured() -> bool:
    return bool(settings.tomtom_api_key.strip())


def classify_congestion(current_speed_kmh: float, free_flow_speed_kmh: float) -> str:
    """Band the current speed by how much of free-flow speed is left."""
    if free_flow_speed_kmh <= 0:
        raise TomTomFlowError("Free-flow speed must be greater than zero.")
    ratio = current_speed_kmh / free_flow_speed_kmh
    if ratio < HEAVY_BELOW:
        return "heavy"
    if ratio < MODERATE_BELOW:
        return "moderate"
    if ratio < LIGHT_BELOW:
        return "light"
    return "free_flow"


async def fetch_segment_flow(
    client: httpx.AsyncClient,
    latitude: float,
    longitude: float,
    *,
    api_version: int = 4,
) -> dict[str, Any]:
    """Read the live flow for the road nearest to one coordinate.

    A response without usable speeds raises ``TomTomFlowError`` so the caller
    can drop that segment rather than colour it with a guess.
    """
    if not tomtom_configured():
        raise TomTomNotConfigured("TOMTOM_API_KEY is not set.")

    response = await client.get(
        FLOW_SEGMENT_URL.format(version=api_version),
        params={
            "key": settings.tomtom_api_key,
            "unit": "KMPH",
            "point": f"{latitude:.6f},{longitude:.6f}",
        },
    )
    response.raise_for_status()

    payload: dict[str, Any] = response.json().get("flowSegmentData") or {}
    current = payload.get("currentSpeed")
    free_flow = payload.get("freeFlowSpeed")
    if not isinstance(current, (int, float)) or not isinstance(free_flow, (int, float)):
        raise TomTomFlowError("Provider response did not include current and free-flow speeds.")
    if free_flow <= 0:
        raise TomTomFlowError("Provider reported a free-flow speed of zero.")

    current_speed = float(current)
    free_flow_speed = float(free_flow)
    return {
        "current_speed_kmh": round(current_speed, 1),
        "free_flow_speed_kmh": round(free_flow_speed, 1),
        "congestion": classify_congestion(current_speed, free_flow_speed),
        "road_closure": bool(payload.get("roadClosure", False)),
        "confidence": payload.get("confidence"),
    }
