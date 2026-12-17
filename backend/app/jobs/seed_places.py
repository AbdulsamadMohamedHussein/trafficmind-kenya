"""Seed Nairobi landmarks (police, hospitals, schools, government, embassies,
airports, bus stops and shopping) from OpenStreetMap.

Data (c) OpenStreetMap contributors, ODbL 1.0. https://www.openstreetmap.org/copyright
Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.seed_places
"""

from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.database import SessionLocal
from app.jobs.seed_road_segments import OVERPASS_ENDPOINTS, fetch_overpass
from app.models import Place

NAIROBI_BBOX = (-1.45, 36.65, -1.16, 37.05)
CACHE_PATH = Path(__file__).resolve().parents[3] / "data" / "raw" / "osm" / "nairobi_places.json"

# Each category maps to the OSM tags that identify it. The order matters: an
# element carrying several of these tags is filed under the first match, so an
# embassy inside a government building is still an embassy.
CATEGORY_TAGS: dict[str, tuple[tuple[str, str], ...]] = {
    "airport": (("aeroway", "aerodrome"),),
    "embassy": (("amenity", "embassy"), ("office", "diplomatic")),
    "government": (("office", "government"), ("amenity", "townhall"), ("building", "government")),
    "police": (("amenity", "police"),),
    "hospital": (("amenity", "hospital"), ("healthcare", "hospital")),
    "school": (("amenity", "school"),),
    "shopping": (("shop", "mall"), ("shop", "department_store"), ("amenity", "marketplace")),
    "bus_stop": (("highway", "bus_stop"), ("amenity", "bus_station")),
}


def classify(tags: dict[str, str]) -> str | None:
    """Return the category an element belongs to, or None if it is none of them."""
    for category, patterns in CATEGORY_TAGS.items():
        for key, value in patterns:
            if tags.get(key) == value:
                return category
    return None


def build_query(
    bbox: tuple[float, float, float, float] = NAIROBI_BBOX,
    categories: tuple[str, ...] | None = None,
) -> str:
    """One category per request: the combined query times out on public mirrors."""
    south, west, north, east = bbox
    area = f"({south},{west},{north},{east})"
    wanted = categories or tuple(CATEGORY_TAGS)
    clauses = []
    for category in wanted:
        for key, value in CATEGORY_TAGS[category]:
            clauses.append(f'nwr["{key}"="{value}"]{area};')
    return "[out:json][timeout:120];(" + "".join(clauses) + ");out center tags;"


def _coordinates(element: dict[str, Any]) -> tuple[float, float] | None:
    if "lat" in element and "lon" in element:
        return float(element["lat"]), float(element["lon"])
    centre = element.get("center") or {}
    if "lat" in centre and "lon" in centre:
        return float(centre["lat"]), float(centre["lon"])
    return None


def iter_place_records(payload: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """Turn Overpass elements into Place keyword arguments."""
    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        category = classify(tags)
        if category is None:
            continue
        coordinates = _coordinates(element)
        if coordinates is None:
            continue
        latitude, longitude = coordinates
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        name = tags.get("name")
        yield {
            "osm_type": str(element.get("type")),
            "osm_id": int(element["id"]),
            "name": str(name)[:160] if name else None,
            "category": category,
            "latitude": latitude,
            "longitude": longitude,
            "city": "Nairobi",
            "data_source": "OpenStreetMap (ODbL)",
        }


def store(records: list[dict[str, Any]], batch_size: int = 500) -> tuple[int, int]:
    inserted = 0
    updated = 0
    session = SessionLocal()
    try:
        existing = {
            (place.osm_type, place.osm_id): place
            for place in session.scalars(select(Place))
        }
        pending: list[Place] = []
        # An element can come back from more than one category query (a hospital
        # inside a government building, say), so the seen set starts from what is
        # already stored and grows as pending rows are queued.
        seen: set[tuple[str, int]] = set(existing)
        for record in records:
            key = (record["osm_type"], record["osm_id"])
            if key in seen:
                continue
            seen.add(key)
            current = existing.get(key)
            if current is None:
                pending.append(Place(**record))
                inserted += 1
                continue
            # A renamed or re-categorised landmark should follow OSM, not drift.
            if (current.name, current.category, current.latitude, current.longitude) != (
                record["name"],
                record["category"],
                record["latitude"],
                record["longitude"],
            ):
                current.name = record["name"]
                current.category = record["category"]
                current.latitude = record["latitude"]
                current.longitude = record["longitude"]
                updated += 1
        for start in range(0, len(pending), batch_size):
            session.add_all(pending[start : start + batch_size])
            session.commit()
        session.commit()
    finally:
        session.close()
    return inserted, updated


def summarise(records: list[dict[str, Any]]) -> str:
    counts: dict[str, int] = {}
    for record in records:
        counts[record["category"]] = counts.get(record["category"], 0) + 1
    return ", ".join(f"{category}={count}" for category, count in sorted(counts.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Nairobi landmarks from OpenStreetMap.")
    parser.add_argument("--bbox", nargs=4, type=float, metavar=("SOUTH", "WEST", "NORTH", "EAST"))
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--refresh", action="store_true", help="Ignore the cached Overpass response")
    args = parser.parse_args()

    bbox = tuple(args.bbox) if args.bbox else NAIROBI_BBOX
    # Cached per category, so a category that fails on this run keeps whatever
    # was fetched last time instead of being overwritten with nothing.
    cache: dict[str, list[dict[str, Any]]] = {}
    if CACHE_PATH.exists() and not args.refresh:
        cached = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        cache = cached.get("categories") or {"legacy": cached.get("elements", [])}
        print(f"Using cached Overpass response from {CACHE_PATH}")

    async def fetch() -> None:
        async with httpx.AsyncClient(trust_env=False) as client:
            for category in CATEGORY_TAGS:
                if cache.get(category):
                    continue
                try:
                    payload = await fetch_overpass(client, build_query(bbox, (category,)), attempts=2)
                except RuntimeError as exc:
                    print(f"  {category}: skipped ({str(exc)[:100]})")
                    continue
                found = payload.get("elements", [])
                if found:
                    cache[category] = found
                print(f"  {category}: {len(found)} element(s)")

    try:
        asyncio.run(fetch())
    except (httpx.HTTPError, RuntimeError) as exc:
        raise SystemExit(f"Overpass request failed: {exc}") from exc

    elements = [element for category in CATEGORY_TAGS for element in cache.get(category, [])]
    if not elements:
        raise SystemExit("No landmarks are available to seed.")
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps({"categories": cache}), encoding="utf-8")
    print(f"Cached Overpass response at {CACHE_PATH}")

    records = list(iter_place_records({"elements": elements}))
    if not records:
        raise SystemExit("Overpass returned no usable landmarks.")
    print(f"parsed {len(records)} landmarks ({summarise(records)})")

    if args.dry_run:
        for record in records[:5]:
            print(f"  {record['category']}: {record['name'] or '(unnamed)'}")
        return

    inserted, updated = store(records)
    print(f"inserted={inserted} updated={updated}")


if __name__ == "__main__":
    main()
