from __future__ import annotations

import os
from typing import Any

import httpx

ROUTES_ENDPOINT = "https://routes.googleapis.com/directions/v2:computeRoutes"
FIELD_MASK = ",".join(
    [
        "routes.duration",
        "routes.distanceMeters",
        "routes.polyline.encodedPolyline",
        "routes.description",
        "routes.routeLabels",
    ]
)


def google_routes_configured() -> bool:
    """True when a server-side Google Maps key is available."""
    return bool(os.getenv("GOOGLE_MAPS_API_KEY", "").strip())


def decode_polyline(encoded: str) -> list[list[float]]:
    """Decode a Google encoded polyline into GeoJSON [longitude, latitude] pairs."""
    coordinates: list[list[float]] = []
    index = 0
    latitude = 0
    longitude = 0
    length = len(encoded)

    while index < length:
        latitude, index = _decode_value(encoded, index, latitude, length)
        longitude, index = _decode_value(encoded, index, longitude, length)
        coordinates.append([longitude / 1e5, latitude / 1e5])

    return coordinates


def _decode_value(encoded: str, index: int, previous: int, length: int) -> tuple[int, int]:
    shift = 0
    result = 0
    while True:
        if index >= length:
            raise ValueError("Truncated encoded polyline.")
        byte = ord(encoded[index]) - 63
        index += 1
        result |= (byte & 0x1F) << shift
        shift += 5
        if byte < 0x20:
            break
    delta = ~(result >> 1) if result & 1 else (result >> 1)
    return previous + delta, index


def _parse_duration(value: str | None) -> int:
    if not value:
        return 0
    return int(round(float(value.rstrip("s"))))


async def compute_traffic_aware_routes(
    client: httpx.AsyncClient,
    origin: dict[str, Any],
    destination: dict[str, Any],
    departure_time: str | None = None,
) -> list[dict[str, Any]]:
    """Call the Google Routes API and return routes in our internal format."""
    api_key = os.getenv("GOOGLE_MAPS_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GOOGLE_MAPS_API_KEY is not configured.")

    body: dict[str, Any] = {
        "origin": {"location": {"latLng": {"latitude": origin["latitude"], "longitude": origin["longitude"]}}},
        "destination": {"location": {"latLng": {"latitude": destination["latitude"], "longitude": destination["longitude"]}}},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_AWARE_OPTIMAL",
        "computeAlternativeRoutes": True,
        "polylineQuality": "HIGH_QUALITY",
        "units": "METRIC",
        "languageCode": "en-KE",
    }
    if departure_time:
        # trafficModel is only valid together with an explicit departure time.
        body["departureTime"] = departure_time
        body["trafficModel"] = "BEST_GUESS"

    response = await client.post(
        ROUTES_ENDPOINT,
        json=body,
        headers={
            "Content-Type": "application/json",
            "X-Goog-Api-Key": api_key,
            "X-Goog-FieldMask": FIELD_MASK,
        },
    )

    if response.status_code >= 400:
        message = "Google Routes API request failed."
        try:
            error = response.json().get("error", {})
            message = error.get("message") or message
        except ValueError:
            pass
        raise RuntimeError(f"{message} (HTTP {response.status_code})")

    routes: list[dict[str, Any]] = []
    for item in response.json().get("routes", []):
        encoded = item.get("polyline", {}).get("encodedPolyline", "")
        if not encoded:
            continue
        routes.append(
            {
                "name": item.get("description") or "",
                "distance_m": item.get("distanceMeters", 0),
                "duration_s": _parse_duration(item.get("duration")),
                "geometry": {"type": "LineString", "coordinates": decode_polyline(encoded)},
            }
        )
    return routes
