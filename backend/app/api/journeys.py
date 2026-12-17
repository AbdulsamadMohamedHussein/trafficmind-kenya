from __future__ import annotations

import asyncio
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import RouteRequest, RouteSegmentsRequest
from app.services.geocoding import geocode
from app.services.google_routes import compute_traffic_aware_routes, google_routes_configured
from app.services.road_matching import match_route_segments

router = APIRouter(tags=["journeys"])

# Very long inter-city routes can produce hundreds of maneuvers; the panel is
# a driver aid, not a full itinerary, so the list is capped.
MAX_ROUTE_STEPS = 100


def _osrm_steps(route_item: dict[str, Any], max_steps: int = MAX_ROUTE_STEPS) -> list[dict[str, Any]]:
    """Flatten OSRM legs into the compact maneuver list the panel renders."""
    steps: list[dict[str, Any]] = []
    for leg in route_item.get("legs", []):
        for step in leg.get("steps", []):
            maneuver = step.get("maneuver") or {}
            steps.append(
                {
                    "name": step.get("name") or "",
                    "maneuver": maneuver.get("type") or "continue",
                    "modifier": maneuver.get("modifier"),
                    "distance_m": step.get("distance", 0.0),
                }
            )
            if len(steps) >= max_steps:
                return steps
    return steps


async def _osrm_routes(
    client: httpx.AsyncClient, points: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Route through every point in order; the first is the start, the last the end."""
    coordinates = ";".join(f"{point['longitude']},{point['latitude']}" for point in points)
    route_url = f"https://router.project-osrm.org/route/v1/driving/{coordinates}"
    response = await client.get(
        route_url,
        params={"alternatives": "true", "overview": "full", "geometries": "geojson", "steps": "true"},
    )
    response.raise_for_status()
    provider_data = response.json()
    if provider_data.get("code") != "Ok":
        raise HTTPException(status_code=502, detail=provider_data.get("message", "Routing provider failed."))
    return [
        {
            "name": "",
            "distance_m": item["distance"],
            "duration_s": item["duration"],
            "geometry": item["geometry"],
            "steps": _osrm_steps(item),
        }
        for item in provider_data.get("routes", [])
    ]


@router.post("/routes/preview")
async def preview_route(request: RouteRequest) -> dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=25) as client:
            if request.origin_coordinates is not None:
                # A live device position needs no geocoding: route from where the
                # vehicle actually is.
                start = {
                    "name": "Current location",
                    "latitude": request.origin_coordinates.latitude,
                    "longitude": request.origin_coordinates.longitude,
                }
            else:
                start = await geocode(client, request.origin)
                # Nominatim asks for at most one request per second.
                await asyncio.sleep(1.1)
            # Stops are geocoded in the order the driver entered them, so the
            # route visits them in sequence. Each one is spaced for Nominatim.
            stops: list[dict[str, Any]] = []
            for waypoint in request.waypoints:
                stops.append(await geocode(client, waypoint))
                await asyncio.sleep(1.1)
            end = await geocode(client, request.destination)
            if google_routes_configured():
                routes = await compute_traffic_aware_routes(client, start, end, request.departure_time)
                provider = "google"
                source = "Google Routes API with traffic-aware routing"
                traffic_note = "Durations are Google traffic-aware estimates for the requested departure time. They are provider estimates, not TrafficMind model predictions."
            else:
                routes = await _osrm_routes(client, [start, *stops, end])
                provider = "osrm"
                source = "OpenStreetMap Nominatim and OSRM demo server"
                traffic_note = "GOOGLE_MAPS_API_KEY is not configured, so these are OSRM routing estimates without live traffic. Add the key to the root .env to enable traffic-aware Google routing."
    except HTTPException:
        raise
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        # Provider text ("Invalid status code '629'...") is not something a
        # traveller should read in the results panel; the cause is kept in the
        # chained exception for the server log.
        raise HTTPException(
            status_code=502,
            detail=(
                "The address search or routing provider is busy or rate limiting "
                "requests. Please try again in a moment."
            ),
        ) from exc
    if not routes:
        raise HTTPException(status_code=404, detail="No driving route was found.")
    return {
        "provider": provider,
        "source": source,
        "origin": start,
        "destination": end,
        "routes": routes,
        "traffic_note": traffic_note,
    }


@router.post("/routes/segments")
def route_segments(request: RouteSegmentsRequest, session: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        segments = match_route_segments(session, request.coordinates, request.tolerance_m)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "segments": segments,
        "matched": len(segments),
        "source": "OpenStreetMap road segments (ODbL)",
        "note": "Segments are matched with a geodesic buffer around the route and computed per request. Route geometry is not stored.",
    }
