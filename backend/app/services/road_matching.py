"""Match route geometry to Nairobi road segments stored from OpenStreetMap."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

MATCH_SQL = text(
    """
    WITH route AS (
        SELECT ST_GeomFromEWKT(:wkt) AS geom
    ), buffer AS (
        SELECT ST_Buffer(geom::geography, :tolerance)::geometry AS geom FROM route
    )
    SELECT rs.id,
           rs.road_name,
           rs.road_type,
           rs.road_class,
           round((ST_Length(ST_Intersection(rs.geometry, buffer.geom)::geography) / 1000.0)::numeric, 3) AS overlap_km,
           round((ST_Length(rs.geometry::geography) / 1000.0)::numeric, 3) AS segment_km,
           ST_AsGeoJSON(rs.geometry) AS geometry
    FROM road_segments rs, buffer
    WHERE ST_Intersects(rs.geometry, buffer.geom)
    ORDER BY overlap_km DESC
    LIMIT :limit
    """
)


def build_route_wkt(coordinates: list[list[float]]) -> str:
    """Build an EWKT linestring from GeoJSON [longitude, latitude] pairs."""
    if len(coordinates) < 2:
        raise ValueError("At least two coordinates are required.")

    parts: list[str] = []
    for index, point in enumerate(coordinates):
        if len(point) != 2:
            raise ValueError(f"Coordinate {index} must be a [longitude, latitude] pair.")
        longitude, latitude = float(point[0]), float(point[1])
        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            raise ValueError(f"Coordinate {index} is outside valid longitude and latitude ranges.")
        parts.append(f"{longitude:.6f} {latitude:.6f}")

    return "SRID=4326;LINESTRING(" + ", ".join(parts) + ")"


def geometry_parts(raw: str | None) -> list[list[list[float]]]:
    """Turn stored GeoJSON into drawable [longitude, latitude] parts.

    Stored segments are LineStrings, but a MultiLineString is returned as one
    part per line so the map never draws a false link between separate pieces.
    """
    if not raw:
        return []
    parsed = json.loads(raw)
    coordinates = parsed.get("coordinates") or []
    parts = coordinates if parsed.get("type") == "MultiLineString" else [coordinates]
    return [
        [[float(point[0]), float(point[1])] for point in part]
        for part in parts
        if len(part) >= 2
    ]


def match_route_segments(
    session: Session,
    coordinates: list[list[float]],
    tolerance_m: float = 40.0,
    limit: int = 15,
) -> list[dict[str, Any]]:
    wkt = build_route_wkt(coordinates)
    rows = session.execute(
        MATCH_SQL, {"wkt": wkt, "tolerance": tolerance_m, "limit": limit}
    ).mappings().all()

    segments: list[dict[str, Any]] = []
    for row in rows:
        overlap_km = float(row["overlap_km"] or 0.0)
        segment_km = float(row["segment_km"] or 0.0)
        segments.append(
            {
                "road_segment_id": row["id"],
                "road_name": row["road_name"],
                "road_type": row["road_type"],
                "road_class": row["road_class"],
                "overlap_km": round(overlap_km, 3),
                "segment_km": round(segment_km, 3),
                "coverage": round(overlap_km / segment_km, 3) if segment_km else 0.0,
                "geometry": geometry_parts(row["geometry"]),
            }
        )
    return segments
