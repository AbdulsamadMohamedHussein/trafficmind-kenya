"""Live traffic flow endpoint.

Congestion colours are provider data (TomTom), never model guesses. Without a
provider key the endpoint answers 503 so the map can stay honestly uncoloured.
"""

from __future__ import annotations

import asyncio
import math
import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import desc, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import TrafficObservation
from app.database import get_db
from app.schemas import RouteIncidentsRequest
from app.services.tomtom import (
    TomTomFlowError,
    TomTomNotConfigured,
    fetch_incidents,
    fetch_segment_flow,
    tomtom_configured,
)

router = APIRouter(tags=["traffic"])

MAX_SEGMENTS = 15

# Whole-network traffic is served as TomTom raster tiles: one request covers
# every road in a tile, where the point API costs one request per road.
FLOW_TILE_URL = "https://api.tomtom.com/traffic/map/4/tile/flow/{style}/{z}/{x}/{y}.png"
# The relative0 style colours every mapped road by how it compares with its own
# free-flow speed, so the layer reads as a traffic map even when nothing is slow.
FLOW_TILE_STYLE = "relative0"
FLOW_TILE_MAX_ZOOM = 18

# Provider tiles change slowly, so a short in-process cache keeps repeat pans and
# reloads from spending the daily request quota.
TILE_CACHE_TTL_SECONDS = 120
# Tiles stay in memory longer than they stay fresh: an expired tile is still a
# better answer than a hole in the overlay when the provider is briefly down.
TILE_STALE_SERVE_SECONDS = 600
# A stale tile is only good for a short while, so the browser comes back soon.
TILE_STALE_MAX_AGE_SECONDS = 30
MAX_CACHED_TILES = 400
_tile_cache: dict[tuple[int, int, int], tuple[float, bytes]] = {}

# TomTom snaps to the road nearest the point it is given, so the lookup point is
# pushed back onto the segment itself; a centroid can fall off a curved road.
MIDPOINT_SQL = text(
    """
    SELECT rs.id,
           rs.road_name,
           ST_Y(ST_ClosestPoint(rs.geometry, ST_Centroid(rs.geometry))) AS latitude,
           ST_X(ST_ClosestPoint(rs.geometry, ST_Centroid(rs.geometry))) AS longitude
    FROM road_segments rs
    WHERE rs.id = ANY(:ids)
      AND rs.geometry IS NOT NULL
    """
)


def _parse_segment_ids(raw: str) -> list[int]:
    ids: list[int] = []
    for chunk in raw.split(","):
        token = chunk.strip()
        if not token:
            continue
        try:
            ids.append(int(token))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail=f"'{token}' is not a road segment ID."
            ) from exc
    if not ids:
        raise HTTPException(status_code=422, detail="At least one segment ID is required.")
    if len(ids) > MAX_SEGMENTS:
        raise HTTPException(
            status_code=422,
            detail=f"At most {MAX_SEGMENTS} segment IDs can be requested at once.",
        )
    return ids


@router.get("/traffic/flow")
async def traffic_flow(segment_ids: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Return live speeds and congestion bands for up to 15 road segments."""
    ids = _parse_segment_ids(segment_ids)
    if not tomtom_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Live traffic colours need a TomTom API key. TOMTOM_API_KEY is not "
                "configured, so roads stay uncoloured rather than showing congestion "
                "that was not observed."
            ),
        )

    rows = session.execute(MIDPOINT_SQL, {"ids": ids}).mappings().all()
    if not rows:
        raise HTTPException(status_code=404, detail="No matching road segments were found.")

    async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
        readings = await asyncio.gather(
            *(
                fetch_segment_flow(client, float(row["latitude"]), float(row["longitude"]))
                for row in rows
            ),
            return_exceptions=True,
        )

    segments: list[dict[str, Any]] = []
    for row, reading in zip(rows, readings):
        # A segment the provider could not describe is dropped, not guessed.
        if isinstance(reading, (TomTomFlowError, httpx.HTTPError)):
            continue
        if isinstance(reading, BaseException):
            raise reading
        segments.append(
            {
                "road_segment_id": row["id"],
                "road_name": row["road_name"],
                "current_speed_kmh": reading["current_speed_kmh"],
                "free_flow_speed_kmh": reading["free_flow_speed_kmh"],
                "congestion": reading["congestion"],
                "road_closure": reading["road_closure"],
                "confidence": reading["confidence"],
                "provider": "TomTom",
            }
        )

    if not segments:
        raise HTTPException(
            status_code=502,
            detail="The live traffic provider returned no usable readings for these roads.",
        )

    return {
        "is_live_traffic": True,
        "provider": "TomTom",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Live speeds are TomTom Flow Segment Data. They are provider "
            "observations, not TrafficMind model predictions."
        ),
        "segments": segments,
    }


@router.get("/traffic/history")
def traffic_history(
    segment_ids: str,
    hours: int = 24,
    limit: int = 200,
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    """Stored provider readings for these roads, newest first.

    Only rows captured by the collection job are returned; an empty list means
    nothing has been captured yet, not that the roads were free-flowing.
    """
    ids = _parse_segment_ids(segment_ids)
    window_hours = max(1, min(hours, 168))
    row_limit = max(1, min(limit, 1000))
    cutoff = datetime.now(timezone.utc) - timedelta(hours=window_hours)
    rows = session.execute(
        select(TrafficObservation)
        .where(TrafficObservation.road_segment_id.in_(ids))
        .where(TrafficObservation.observed_at >= cutoff)
        .order_by(desc(TrafficObservation.observed_at))
        .limit(row_limit)
    ).scalars().all()

    return {
        "count": len(rows),
        "window_hours": window_hours,
        "note": (
            "Stored provider observations from the TrafficMind collection job. "
            "Missing rows mean the job did not capture that road in this window."
        ),
        "observations": [
            {
                "road_segment_id": row.road_segment_id,
                "observed_at": row.observed_at.isoformat(),
                "average_speed_kmh": row.average_speed_kmh,
                "congestion_level": row.congestion_level,
                "quality_flag": row.quality_flag,
                "data_source": row.data_source,
            }
            for row in rows
        ],
    }


# The page also answers "what is Nairobi like right now?" before any journey
# has been planned, so the same endpoint accepts an empty route and reports the
# whole city box.
NAIROBI_BBOX = (36.66, -1.47, 37.12, -1.16)

# Provider incidents are cached in-process: one city box is a single upstream
# request, and the page may ask again on every route change.
INCIDENT_CACHE_TTL_SECONDS = 120
MAX_CACHED_BOXES = 32
_incident_cache: dict[tuple[float, ...], tuple[float, list[dict[str, Any]]]] = {}

# A long motorway line is thinned before the distance test: at city scale the
# route still follows its own curves, and the loop stays small.
MAX_ROUTE_SAMPLES = 600
EARTH_RADIUS_METRES = 6371000.0


def _validated_route(coordinates: list[list[float]]) -> list[tuple[float, float]]:
    """Longitude/latitude pairs, rejecting anything that is not a real position."""
    pairs: list[tuple[float, float]] = []
    for point in coordinates:
        if len(point) < 2:
            raise HTTPException(
                status_code=422, detail="Each route point needs a longitude and a latitude."
            )
        longitude, latitude = float(point[0]), float(point[1])
        if not -180.0 <= longitude <= 180.0 or not -90.0 <= latitude <= 90.0:
            raise HTTPException(
                status_code=422,
                detail=f"[{longitude}, {latitude}] is outside the world, so it cannot be a route point.",
            )
        pairs.append((longitude, latitude))
    return pairs


def _bbox_around(route: list[tuple[float, float]], padding_degrees: float) -> tuple[float, float, float, float]:
    longitudes = [point[0] for point in route]
    latitudes = [point[1] for point in route]
    return (
        min(longitudes) - padding_degrees,
        min(latitudes) - padding_degrees,
        max(longitudes) + padding_degrees,
        max(latitudes) + padding_degrees,
    )


def _thin_route(route: list[tuple[float, float]], max_points: int = MAX_ROUTE_SAMPLES) -> list[tuple[float, float]]:
    if len(route) <= max_points:
        return route
    step = len(route) / max_points
    thinned = [route[int(index * step)] for index in range(max_points - 1)]
    thinned.append(route[-1])
    return thinned


def _local_offset(latitude: float, longitude: float, origin_latitude: float, origin_longitude: float) -> tuple[float, float]:
    """Metres east and north of an origin; accurate to a few metres at city scale."""
    east = (
        math.radians(longitude - origin_longitude)
        * math.cos(math.radians((latitude + origin_latitude) / 2))
        * EARTH_RADIUS_METRES
    )
    north = math.radians(latitude - origin_latitude) * EARTH_RADIUS_METRES
    return east, north


def _metres_from_line(latitude: float, longitude: float, line: list[tuple[float, float]]) -> float:
    """Shortest distance from a point to a line, measured to its segments."""
    best = float("inf")
    previous: tuple[float, float] | None = None
    for point_longitude, point_latitude in line:
        east, north = _local_offset(point_latitude, point_longitude, latitude, longitude)
        if previous is None:
            best = min(best, math.hypot(east, north))
        else:
            start_east, start_north = previous
            delta_east, delta_north = east - start_east, north - start_north
            length_squared = delta_east * delta_east + delta_north * delta_north
            if length_squared == 0:
                distance = math.hypot(start_east, start_north)
            else:
                # Projection of the origin onto this segment, clamped to its ends.
                t = max(
                    0.0,
                    min(1.0, -(start_east * delta_east + start_north * delta_north) / length_squared),
                )
                distance = math.hypot(start_east + t * delta_east, start_north + t * delta_north)
            best = min(best, distance)
        previous = (east, north)
    return best


def _incident_out(incident: dict[str, Any], distance_m: int | None = None) -> dict[str, Any]:
    """One incident as the page needs it, without its full line geometry."""
    first_longitude, first_latitude = incident["points"][0]
    output = {
        "category": incident["category"],
        "group": incident["group"],
        "description": incident["description"],
        "from": incident["from"],
        "to": incident["to"],
        "road_numbers": incident["road_numbers"],
        "delay_minutes": incident["delay_minutes"],
        "length_m": incident["length_m"],
        "magnitude": incident["magnitude"],
        # Kept only for the sort below; the page never needs the raw code.
        "magnitude_code": incident["magnitude_code"],
        "latitude": first_latitude,
        "longitude": first_longitude,
    }
    if distance_m is not None:
        output["distance_m"] = distance_m
    return output


def _incident_sort_key(incident: dict[str, Any]) -> tuple[int, int, int]:
    """Most disruptive first: severity, then delay, then proximity."""
    return (
        -incident.get("magnitude_code", 0),
        -incident.get("delay_minutes", 0),
        incident.get("distance_m", 0),
    )


async def _incidents_for_bbox(
    bbox: tuple[float, float, float, float],
) -> list[dict[str, Any]]:
    cache_key = tuple(round(value, 3) for value in bbox)
    now = time.monotonic()
    cached = _incident_cache.get(cache_key)
    if cached and now - cached[0] < INCIDENT_CACHE_TTL_SECONDS:
        return cached[1]

    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False) as client:
            incidents = await fetch_incidents(client, bbox)
    except TomTomNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="The live traffic provider could not return incidents for this area.",
        ) from exc

    if len(_incident_cache) >= MAX_CACHED_BOXES:
        oldest = min(_incident_cache, key=lambda key: _incident_cache[key][0])
        _incident_cache.pop(oldest, None)
    _incident_cache[cache_key] = (now, incidents)
    return incidents


@router.post("/traffic/incidents")
async def traffic_incidents(payload: RouteIncidentsRequest) -> dict[str, Any]:
    """TomTom incidents on a route, or across Nairobi when no route is given.

    Every incident is provider data. Nothing is inferred from speed alone, and
    an empty answer means the provider lists nothing here, not that the road is
    clear.
    """
    if not tomtom_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "Incidents need a TomTom API key. TOMTOM_API_KEY is not configured, "
                "so no incident list is shown rather than one that was invented."
            ),
        )

    if payload.coordinates:
        route = _validated_route(payload.coordinates)
        # A small margin keeps incidents just beside the line inside the box the
        # provider searches.
        padding = max(0.01, payload.radius_m / 111_000 * 2)
        bbox = _bbox_around(route, padding)
        mode = "route"
    else:
        route = []
        bbox = NAIROBI_BBOX
        mode = "city"

    incidents = await _incidents_for_bbox(bbox)

    counts = {group: 0 for group in ("accident", "jam", "roadworks", "lane_closed", "closure", "other")}
    for incident in incidents:
        counts[incident["group"]] = counts.get(incident["group"], 0) + 1

    if mode == "route":
        line = _thin_route(route)
        matched: list[dict[str, Any]] = []
        for incident in incidents:
            distance = min(
                _metres_from_line(point[1], point[0], line) for point in incident["points"]
            )
            if distance <= payload.radius_m:
                matched.append(_incident_out(incident, int(round(distance))))
        matched.sort(key=_incident_sort_key)
        reported = matched[: payload.limit]
    else:
        ordered = sorted(incidents, key=_incident_sort_key)
        reported = [_incident_out(incident) for incident in ordered[: payload.limit]]

    for item in reported:
        item.pop("magnitude_code", None)

    note = (
        "Incidents are TomTom Traffic Incidents, filtered by geography only. "
        "They are provider reports, not TrafficMind measurements, and a road "
        "with no incident listed may still be congested."
    )

    return {
        "provider": "TomTom",
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "bbox": [round(value, 5) for value in bbox],
        "radius_m": payload.radius_m if mode == "route" else None,
        "total_in_area": len(incidents),
        "counts": counts,
        "matched": len(reported) if mode == "route" else None,
        "incidents": reported,
        "note": note,
    }


def _prune_tile_cache(now: float) -> None:
    """Drop tiles past the fallback window, and the oldest if the cache is too large."""
    expired = [key for key, (stored_at, _) in _tile_cache.items() if now - stored_at >= TILE_STALE_SERVE_SECONDS]
    for key in expired:
        _tile_cache.pop(key, None)
    while len(_tile_cache) >= MAX_CACHED_TILES:
        oldest = min(_tile_cache, key=lambda key: _tile_cache[key][0])
        _tile_cache.pop(oldest, None)


# A map view asks for a dozen tiles at once; the provider throttles bursts, so
# the proxy paces the calls.
_TILE_CONCURRENCY = asyncio.Semaphore(4)

# Three attempts with growing, slightly randomised waits. Jitter matters because
# a burst of tiles fails together and would otherwise retry in lockstep, hitting
# the throttled provider with the same spike again.
TILE_MAX_ATTEMPTS = 3
TILE_BACKOFF_SECONDS = (0.25, 0.6)
TILE_BACKOFF_JITTER_SECONDS = 0.15
TILE_TIMEOUT_SECONDS = 8
# A rejected key or a tile that does not exist will not fix itself, so retrying
# only spends quota and delays the fallback.
_PERMANENT_TILE_STATUSES = frozenset({401, 402, 403, 404})


async def _fetch_tile(z: int, x: int, y: int) -> bytes:
    last_error: Exception | None = None
    for attempt in range(TILE_MAX_ATTEMPTS):
        try:
            # The slot is released while a retry waits, so one flaky tile cannot
            # hold up the rest of the view.
            async with _TILE_CONCURRENCY:
                async with httpx.AsyncClient(timeout=TILE_TIMEOUT_SECONDS, trust_env=False) as client:
                    upstream = await client.get(
                        FLOW_TILE_URL.format(style=FLOW_TILE_STYLE, z=z, x=x, y=y),
                        params={"key": settings.tomtom_api_key, "tileSize": 256},
                    )
                    upstream.raise_for_status()
                    if upstream.content:
                        return upstream.content
                    last_error = httpx.HTTPError("The provider returned an empty tile.")
        except httpx.HTTPStatusError as exc:
            last_error = exc
            if exc.response.status_code in _PERMANENT_TILE_STATUSES:
                break
        except httpx.HTTPError as exc:
            last_error = exc
        if attempt < TILE_MAX_ATTEMPTS - 1:
            delay = TILE_BACKOFF_SECONDS[attempt] + random.uniform(0, TILE_BACKOFF_JITTER_SECONDS)
            await asyncio.sleep(delay)
    raise HTTPException(
        status_code=502,
        detail="The live traffic provider could not serve this map tile.",
    ) from last_error


@router.get("/traffic/tiles/{z}/{x}/{y}.png")
async def traffic_tile(z: int, x: int, y: int) -> Response:
    """Proxy TomTom's traffic flow tiles so the API key never reaches the browser.

    One tile colours every road inside it, so the map can show congestion beyond
    the few segments matched to a route without spending one request per road.
    """
    if not tomtom_configured():
        raise HTTPException(
            status_code=503,
            detail=(
                "The traffic overlay needs a TomTom API key. TOMTOM_API_KEY is not "
                "configured, so the map stays uncoloured rather than showing "
                "congestion that was not observed."
            ),
        )
    if not 0 <= z <= FLOW_TILE_MAX_ZOOM:
        raise HTTPException(status_code=422, detail=f"Zoom must be between 0 and {FLOW_TILE_MAX_ZOOM}.")
    limit = (1 << z) - 1
    if not (0 <= x <= limit and 0 <= y <= limit):
        raise HTTPException(status_code=422, detail="Tile coordinates are outside this zoom level.")

    cache_key = (z, x, y)
    now = time.monotonic()
    cached = _tile_cache.get(cache_key)
    if cached and now - cached[0] < TILE_CACHE_TTL_SECONDS:
        return Response(
            content=cached[1],
            media_type="image/png",
            headers={"Cache-Control": f"public, max-age={TILE_CACHE_TTL_SECONDS}"},
        )

    try:
        content = await _fetch_tile(z, x, y)
    except HTTPException:
        # A slightly older tile beats a hole in the overlay, and a couple of
        # minutes extra age is within normal traffic-data latency. It is served
        # with a short max-age and a stale marker so nothing claims it is current.
        stored = _tile_cache.get(cache_key)
        if stored is None or time.monotonic() - stored[0] > TILE_STALE_SERVE_SECONDS:
            raise
        return Response(
            content=stored[1],
            media_type="image/png",
            headers={
                "Cache-Control": f"public, max-age={TILE_STALE_MAX_AGE_SECONDS}",
                "X-Tile-State": "stale",
            },
        )
    _prune_tile_cache(now)
    _tile_cache[cache_key] = (now, content)
    return Response(
        content=content,
        media_type="image/png",
        headers={"Cache-Control": f"public, max-age={TILE_CACHE_TTL_SECONDS}"},
    )
