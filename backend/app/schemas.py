from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class Coordinate(BaseModel):
    latitude: float = Field(ge=-90, le=90, description="WGS84 latitude")
    longitude: float = Field(ge=-180, le=180, description="WGS84 longitude")


class RouteRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    waypoints: list[str] = Field(
        default_factory=list,
        max_length=3,
        description=(
            "Optional stops between origin and destination, in driving order. "
            "Capped at three so the geocoder is never asked for an unbounded list."
        ),
    )
    departure_time: str | None = Field(
        default=None,
        max_length=40,
        description="ISO 8601 departure time for traffic-aware routing",
    )
    origin_coordinates: Coordinate | None = Field(
        default=None,
        description=(
            "Live device position. When present it is used as the route origin "
            "instead of geocoding the origin text, so a moving vehicle can be "
            "re-routed from where it actually is."
        ),
    )


class RouteWeatherRequest(BaseModel):
    coordinates: list[list[float]] = Field(
        min_length=2,
        max_length=3000,
        description="GeoJSON [longitude, latitude] pairs along the route",
    )
    samples: int = Field(default=3, ge=2, le=6, description="Number of evenly spaced weather samples")


class RouteSegmentsRequest(BaseModel):
    coordinates: list[list[float]] = Field(
        min_length=2,
        max_length=5000,
        description="GeoJSON [longitude, latitude] pairs along the route",
    )
    tolerance_m: float = Field(
        default=40.0,
        ge=5.0,
        le=200.0,
        description="Geodesic buffer used to decide which road segments belong to the route",
    )


class SegmentPredictionRequest(BaseModel):
    segment_ids: list[int] = Field(
        min_length=1,
        max_length=50,
        description="Road segment IDs to generate demonstration predictions for",
    )
    reference_time: datetime | None = Field(
        default=None,
        description="ISO 8601 timestamp used for time-of-day features. Defaults to now.",
    )


class RouteIncidentsRequest(BaseModel):
    coordinates: list[list[float]] = Field(
        default_factory=list,
        max_length=5000,
        description=(
            "GeoJSON [longitude, latitude] pairs along the route. When empty the "
            "request reports the whole Nairobi area instead of one journey."
        ),
    )
    radius_m: float = Field(
        default=400.0,
        ge=50.0,
        le=2000.0,
        description="How close an incident must be to the route line to be reported",
    )
    limit: int = Field(default=8, ge=1, le=25, description="Most incidents to return")
