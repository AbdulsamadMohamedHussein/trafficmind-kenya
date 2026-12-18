"""Live traffic flow endpoint.

Congestion colours are provider data (TomTom), never model guesses. Without a
provider key the endpoint answers 503 so the map can stay honestly uncoloured.
"""

from __future__ import annotations

import asyncio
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
from app.services.tomtom import TomTomFlowError, fetch_segment_flow, tomtom_configured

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
