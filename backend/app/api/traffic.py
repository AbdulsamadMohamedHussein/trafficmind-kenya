"""Live traffic flow endpoint.

Congestion colours are provider data (TomTom), never model guesses. Without a
provider key the endpoint answers 503 so the map can stay honestly uncoloured.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_db
from app.services.tomtom import TomTomFlowError, fetch_segment_flow, tomtom_configured

router = APIRouter(tags=["traffic"])

MAX_SEGMENTS = 15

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
