"""Seed Nairobi road segments from OpenStreetMap.

Data (c) OpenStreetMap contributors, ODbL 1.0. https://www.openstreetmap.org/copyright
Run from the backend folder:
    .\\.venv\\Scripts\\python.exe -m app.jobs.seed_road_segments
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select

from app.database import SessionLocal
from app.models import RoadSegment

OVERPASS_URL = "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
# overpass-api.de permanently bans this network and some mirrors return HTML, so try several.
OVERPASS_ENDPOINTS = (
    OVERPASS_URL,
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
# overpass-api.de answers 406 to requests without a User-Agent.
OVERPASS_HEADERS = {"User-Agent": "TrafficMindKenya/1.0 (OSM ODbL data ingest)"}
CACHE_PATH = Path(__file__).resolve().parents[3] / "data" / "raw" / "osm" / "nairobi_roads.json"
# south, west, north, east around Nairobi
NAIROBI_BBOX = (-1.45, 36.65, -1.16, 37.05)
HIGHWAY_CLASSES = ("motorway", "trunk", "primary", "secondary", "tertiary")
ROAD_CLASS_BY_TYPE = {
    "motorway": "highway",
    "trunk": "highway",
    "primary": "major",
    "secondary": "secondary",
    "tertiary": "local",
}


def build_query(bbox: tuple[float, float, float, float] = NAIROBI_BBOX) -> str:
    south, west, north, east = bbox
    pattern = "|".join(HIGHWAY_CLASSES)
    return (
        "[out:json][timeout:180];"
        f'way["highway"~"^({pattern})$"]({south},{west},{north},{east});'
        "out geom;"
    )


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def line_length_km(coordinates: list[tuple[float, float]]) -> float:
    return sum(
        haversine_km(*coordinates[index], *coordinates[index + 1]) for index in range(len(coordinates) - 1)
    )


def parse_speed_limit(tags: dict[str, str]) -> float | None:
    raw = tags.get("maxspeed")
    if not raw:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)", str(raw))
    if not match:
        return None
    value = float(match.group(1))
    if "mph" in str(raw).lower():
        value *= 1.60934
    if value <= 0 or value > 200:
        return None
    return round(value, 1)


def iter_way_records(payload: dict[str, Any]) -> Iterable[dict[str, Any]]:
    """Convert Overpass ways into RoadSegment keyword arguments."""
    for element in payload.get("elements", []):
        if element.get("type") != "way":
            continue
        tags = element.get("tags") or {}
        highway = tags.get("highway")
        if highway not in HIGHWAY_CLASSES:
            continue
        coordinates = [
            (float(node["lat"]), float(node["lon"]))
            for node in (element.get("geometry") or [])
            if "lat" in node and "lon" in node
        ]
        if len(coordinates) < 2:
            continue
        length_km = line_length_km(coordinates)
        if length_km < 0.01:
            continue
        name = tags.get("name") or tags.get("ref") or f"Unnamed {highway}"
        wkt = "SRID=4326;LINESTRING(" + ", ".join(f"{lon} {lat}" for lat, lon in coordinates) + ")"
        yield {
            "osm_way_id": element.get("id"),
            "road_name": str(name)[:160],
            "road_type": highway,
            "road_class": ROAD_CLASS_BY_TYPE[highway],
            "length_km": round(length_km, 3),
            "speed_limit_kmh": parse_speed_limit(tags),
            "geometry": wkt,
            "city": "Nairobi",
            "county": "Nairobi",
            "data_source": "OpenStreetMap (ODbL)",
        }


async def fetch_overpass(client: httpx.AsyncClient, query: str, attempts: int = 3) -> dict[str, Any]:
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        for endpoint in OVERPASS_ENDPOINTS:
            try:
                response = await client.post(
                    endpoint, data={"data": query}, timeout=180, headers=OVERPASS_HEADERS
                )
                if response.status_code != 200:
                    errors.append(f"{endpoint}: HTTP {response.status_code}")
                    continue
                if "json" not in response.headers.get("content-type", ""):
                    errors.append(f"{endpoint}: non-JSON response")
                    continue
                payload = response.json()
                if "error" in payload:
                    errors.append(f"{endpoint}: {str(payload['error'])[:120]}")
                    continue
                if "elements" not in payload:
                    errors.append(f"{endpoint}: no elements")
                    continue
                return payload
            except httpx.HTTPError as exc:
                errors.append(f"{endpoint}: {exc}")
        if attempt < attempts:
            await asyncio.sleep(5 * attempt)
    raise RuntimeError("All Overpass endpoints failed: " + " | ".join(errors[-6:]))


def store(records: list[dict[str, Any]], batch_size: int = 500) -> tuple[int, int, float]:
    inserted = 0
    skipped = 0
    stored_km = 0.0

    session = SessionLocal()
    try:
        ids = [record["osm_way_id"] for record in records if record["osm_way_id"] is not None]
        existing: set[int] = set()
        for start in range(0, len(ids), 1000):
            existing.update(
                session.scalars(
                    select(RoadSegment.osm_way_id).where(RoadSegment.osm_way_id.in_(ids[start : start + 1000]))
                )
            )

        pending: list[RoadSegment] = []
        for record in records:
            if record["osm_way_id"] in existing:
                skipped += 1
                continue
            pending.append(RoadSegment(**record))
            stored_km += record["length_km"]

        for start in range(0, len(pending), batch_size):
            batch = pending[start : start + batch_size]
            session.add_all(batch)
            session.commit()
            inserted += len(batch)
    finally:
        session.close()

    return inserted, skipped, stored_km


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Nairobi road segments from OpenStreetMap.")
    parser.add_argument("--bbox", nargs=4, type=float, metavar=("SOUTH", "WEST", "NORTH", "EAST"))
    parser.add_argument("--dry-run", action="store_true", help="Fetch and summarise without writing to the database")
    parser.add_argument("--max-segments", type=int, default=None, help="Only keep the longest N segments")
    parser.add_argument("--refresh", action="store_true", help="Ignore the cached Overpass response")
    parser.add_argument("--cache-path", default=None, help="Where to cache the raw Overpass JSON")
    args = parser.parse_args()

    bbox = tuple(args.bbox) if args.bbox else NAIROBI_BBOX
    query = build_query(bbox)
    cache_path = Path(args.cache_path) if args.cache_path else CACHE_PATH

    async def run() -> dict[str, Any]:
        # Direct connection: the local HTTP proxy times out on this mirror.
        async with httpx.AsyncClient(trust_env=False) as client:
            return await fetch_overpass(client, query)

    payload: dict[str, Any] | None = None
    if cache_path.exists() and not args.refresh:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
        print(f"Using cached Overpass response from {cache_path}")

    if payload is None:
        try:
            payload = asyncio.run(run())
        except (httpx.HTTPError, RuntimeError) as exc:
            raise SystemExit(f"Overpass request failed: {exc}") from exc
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(payload), encoding="utf-8")
        print(f"Cached Overpass response at {cache_path}")

    records = list(iter_way_records(payload))
    if args.max_segments:
        records = sorted(records, key=lambda record: record["length_km"], reverse=True)[: args.max_segments]
    if not records:
        raise SystemExit("Overpass returned no usable Nairobi road segments.")

    total_km = sum(record["length_km"] for record in records)
    print(f"parsed {len(records)} segments covering {total_km:.1f} km")

    if args.dry_run:
        for record in records[:5]:
            print(f"  {record['road_name']} ({record['road_type']}), {record['length_km']} km")
        return

    inserted, skipped, stored_km = store(records)
    print(f"inserted={inserted} skipped={skipped} new_km={stored_km:.1f}")


if __name__ == "__main__":
    main()
