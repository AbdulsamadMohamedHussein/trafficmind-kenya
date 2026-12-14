from __future__ import annotations

from pydantic import BaseModel, Field


class RouteRequest(BaseModel):
    origin: str = Field(min_length=2, max_length=160)
    destination: str = Field(min_length=2, max_length=160)
    departure_time: str | None = Field(
        default=None,
        max_length=40,
        description="ISO 8601 departure time for traffic-aware routing",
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
