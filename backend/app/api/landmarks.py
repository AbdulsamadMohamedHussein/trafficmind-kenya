"""Landmarks for the map: police posts, hospitals, embassies, bus stops...

Served from the seeded `places` table rather than a live upstream call, so
panning the map costs nothing and nothing can be shown that was not seeded from
a recorded source.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.jobs.seed_places import CATEGORY_TAGS
from app.models import Place

router = APIRouter(tags=["landmarks"])

MAX_RESULTS = 800


@router.get("/landmarks/categories")
def landmark_categories() -> dict[str, Any]:
    """The categories the map can switch on, in the order they should appear."""
    return {
        "categories": [
            {"key": key, "label": LABELS[key]} for key in CATEGORY_TAGS
        ],
        "note": "Landmarks come from OpenStreetMap, not from TrafficMind predictions.",
    }


LABELS = {
    "police": "Police",
    "hospital": "Hospitals",
    "school": "Schools",
    "government": "Government",
    "embassy": "Embassies",
    "airport": "Airports",
    "bus_stop": "Bus stops",
    "shopping": "Shopping",
}


@router.get("/landmarks")
def list_landmarks(
    south: float = Query(..., ge=-90, le=90),
    west: float = Query(..., ge=-180, le=180),
    north: float = Query(..., ge=-90, le=90),
    east: float = Query(..., ge=-180, le=180),
    categories: str | None = Query(
        default=None,
        description="Comma-separated category keys; omit for every category",
    ),
    limit: int = Query(
        default=MAX_RESULTS,
        ge=1,
        le=MAX_RESULTS,
        description="Maximum places returned per category, so no layer crowds out the others",
    ),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if south >= north or west >= east:
        raise HTTPException(status_code=422, detail="Give a bounding box with south < north and west < east.")

    requested = [part.strip() for part in (categories or "").split(",") if part.strip()]
    unknown = [key for key in requested if key not in CATEGORY_TAGS]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=f"Unknown landmark category: {', '.join(unknown)}.",
        )

    places: list[Place] = []
    counts: dict[str, int] = {}
    # Queried one category at a time so a road with 500 bus stops cannot use the
    # whole budget and hide the hospitals in the same view.
    for category in requested or list(CATEGORY_TAGS):
        rows = list(
            db.scalars(
                select(Place)
                .where(
                    Place.category == category,
                    Place.latitude >= south,
                    Place.latitude <= north,
                    Place.longitude >= west,
                    Place.longitude <= east,
                )
                .order_by(Place.name)
                .limit(limit)
            )
        )
        counts[category] = len(rows)
        places.extend(rows)

    return {
        "count": len(places),
        "counts": counts,
        "truncated": any(total >= limit for total in counts.values()),
        "source": "OpenStreetMap (ODbL)",
        "note": "Landmarks are mapped places, not live status: a hospital shown here is not reporting capacity.",
        "places": [
            {
                "id": place.id,
                "name": place.name,
                "category": place.category,
                "latitude": place.latitude,
                "longitude": place.longitude,
            }
            for place in places
        ],
    }
