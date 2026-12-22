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
INCIDENTS_URL = "https://api.tomtom.com/traffic/services/5/incidentDetails"

# Only the fields the page shows are requested, which keeps the answer small
# enough to parse for a whole city box.
INCIDENT_FIELDS = (
    "{incidents{type,geometry{type,coordinates},"
    "properties{iconCategory,magnitudeOfDelay,"
    "events{description,code,iconCategory},from,to,length,delay,roadNumbers}}}"
)

# Provider icon categories. Anything outside this table is labelled from the
# provider's own event description instead of being guessed.
INCIDENT_CATEGORIES: dict[int, str] = {
    1: "Accident",
    2: "Fog",
    3: "Dangerous conditions",
    4: "Rain",
    5: "Ice",
    6: "Queuing traffic",
    7: "Lane closed",
    8: "Road works",
    9: "Road closed",
    10: "Carriageway closed",
}

# Broad buckets the page counts, so one provider category never appears twice.
INCIDENT_GROUPS: dict[int, str] = {
    1: "accident",
    6: "jam",
    7: "lane_closed",
    8: "roadworks",
    9: "closure",
    10: "closure",
}

DELAY_MAGNITUDES: dict[int, str] = {0: "unknown", 1: "minor", 2: "moderate", 3: "major"}

# A long incident line would bloat one JSON answer for no visible gain.
MAX_INCIDENT_POINTS = 120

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


def incident_category(icon_category: int) -> str:
    """Provider category as a readable label, falling back to a neutral one."""
    return INCIDENT_CATEGORIES.get(icon_category, "Other incident")


def incident_group(icon_category: int) -> str:
    """Broad bucket used for the counts, so the page never double-counts."""
    return INCIDENT_GROUPS.get(icon_category, "other")


def _flatten_points(geometry: dict[str, Any]) -> list[list[float]]:
    """Every [longitude, latitude] pair in a Point, LineString or MultiLineString."""
    geo_type = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if not coordinates:
        return []
    if geo_type == "Point":
        points = [coordinates]
    elif geo_type == "MultiLineString":
        points = [point for line in coordinates for point in line]
    else:
        points = list(coordinates)
    cleaned: list[list[float]] = []
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        try:
            longitude = float(point[0])
            latitude = float(point[1])
        except (TypeError, ValueError):
            continue
        cleaned.append([longitude, latitude])
    return cleaned


def _event_description(properties: dict[str, Any], icon_category: int) -> str:
    """The provider's own words, which outrank our category table."""
    for event in properties.get("events") or []:
        description = str(event.get("description") or "").strip()
        if description:
            return description
    return incident_category(icon_category)


async def fetch_incidents(
    client: httpx.AsyncClient,
    bbox: tuple[float, float, float, float],
    *,
    language: str = "en-GB",
) -> list[dict[str, Any]]:
    """Incidents currently in force inside a box, as normalised dictionaries.

    ``bbox`` is (min longitude, min latitude, max longitude, max latitude).
    An incident without usable geometry is dropped: nothing is placed on the
    map from a guess.
    """
    if not tomtom_configured():
        raise TomTomNotConfigured("TOMTOM_API_KEY is not set.")

    response = await client.get(
        INCIDENTS_URL,
        params={
            "key": settings.tomtom_api_key,
            "bbox": ",".join(f"{value:.5f}" for value in bbox),
            "fields": INCIDENT_FIELDS,
            "language": language,
            "timeValidityFilter": "present",
        },
    )
    response.raise_for_status()

    incidents: list[dict[str, Any]] = []
    for feature in response.json().get("incidents") or []:
        properties: dict[str, Any] = feature.get("properties") or {}
        points = _flatten_points(feature.get("geometry") or {})
        if not points:
            continue
        try:
            icon_category = int(properties.get("iconCategory"))
        except (TypeError, ValueError):
            icon_category = 0
        try:
            magnitude = int(properties.get("magnitudeOfDelay") or 0)
        except (TypeError, ValueError):
            magnitude = 0
        try:
            delay_seconds = float(properties.get("delay") or 0)
        except (TypeError, ValueError):
            delay_seconds = 0.0
        try:
            length_metres = float(properties.get("length") or 0)
        except (TypeError, ValueError):
            length_metres = 0.0

        road_numbers = [
            str(number) for number in (properties.get("roadNumbers") or []) if str(number).strip()
        ]
        incidents.append(
            {
                "category": incident_category(icon_category),
                "group": incident_group(icon_category),
                "description": _event_description(properties, icon_category),
                "from": (properties.get("from") or "").strip() or None,
                "to": (properties.get("to") or "").strip() or None,
                "road_numbers": road_numbers,
                "delay_minutes": int(round(delay_seconds / 60)),
                "length_m": int(round(length_metres)),
                "magnitude": DELAY_MAGNITUDES.get(magnitude, "unknown"),
                # TomTom also sends 4 for "undefined"; only 1-3 rank severity.
                "magnitude_code": magnitude if magnitude in (1, 2, 3) else 0,
                "points": points[:MAX_INCIDENT_POINTS],
            }
        )
    return incidents

