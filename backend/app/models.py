from __future__ import annotations

from datetime import date, datetime
from typing import Any

from geoalchemy2 import Geometry
from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class RoadSegment(Base):
    __tablename__ = "road_segments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    road_name: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    road_type: Mapped[str | None] = mapped_column(String(80))
    road_class: Mapped[str | None] = mapped_column(String(40))
    length_km: Mapped[float | None] = mapped_column(Float)
    speed_limit_kmh: Mapped[float | None] = mapped_column(Float)
    capacity_estimate: Mapped[int | None] = mapped_column(Integer)
    geometry: Mapped[Any | None] = mapped_column(Geometry("LINESTRING", srid=4326, spatial_index=False))
    city: Mapped[str | None] = mapped_column(String(80), index=True)
    county: Mapped[str | None] = mapped_column(String(80), index=True)
    osm_way_id: Mapped[int | None] = mapped_column(BigInteger)
    data_source: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_road_segments_geometry", "geometry", postgresql_using="gist"),
        UniqueConstraint("osm_way_id", name="uq_road_segments_osm_way_id"),
    )


class Place(Base):
    """A named point of interest: police post, hospital, embassy, bus stop...

    Seeded from OpenStreetMap so the map can show landmarks without calling a
    paid places API on every pan.
    """

    __tablename__ = "places"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    osm_type: Mapped[str] = mapped_column(String(16), nullable=False)
    osm_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    name: Mapped[str | None] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    city: Mapped[str | None] = mapped_column(String(80))
    data_source: Mapped[str | None] = mapped_column(String(80))

    __table_args__ = (
        UniqueConstraint("osm_type", "osm_id", name="uq_places_osm"),
        Index("ix_places_bounds", "latitude", "longitude"),
    )


class TrafficObservation(Base):
    __tablename__ = "traffic_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    road_segment_id: Mapped[int] = mapped_column(ForeignKey("road_segments.id"), nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    average_speed_kmh: Mapped[float | None] = mapped_column(Float)
    vehicle_count: Mapped[int | None] = mapped_column(Integer)
    occupancy: Mapped[float | None] = mapped_column(Float)
    congestion_level: Mapped[str | None] = mapped_column(String(40))
    data_source: Mapped[str | None] = mapped_column(String(80))
    quality_flag: Mapped[str | None] = mapped_column(String(40))

    __table_args__ = (
        UniqueConstraint(
            "road_segment_id",
            "observed_at",
            "data_source",
            name="uq_traffic_observations_segment_time_source",
        ),
        Index("ix_traffic_observations_segment_time", "road_segment_id", "observed_at"),
    )


class WeatherObservation(Base):
    __tablename__ = "weather_observations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    temperature_c: Mapped[float | None] = mapped_column(Float)
    rainfall_mm: Mapped[float | None] = mapped_column(Float)
    humidity_percent: Mapped[float | None] = mapped_column(Float)
    wind_speed_kmh: Mapped[float | None] = mapped_column(Float)
    visibility_km: Mapped[float | None] = mapped_column(Float)
    weather_code: Mapped[int | None] = mapped_column(Integer)
    data_source: Mapped[str | None] = mapped_column(String(80))


class TrafficIncident(Base):
    __tablename__ = "traffic_incidents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    incident_type: Mapped[str] = mapped_column(String(60), nullable=False)
    road_segment_id: Mapped[int | None] = mapped_column(ForeignKey("road_segments.id"), index=True)
    location: Mapped[Any | None] = mapped_column(Geometry("POINT", srid=4326, spatial_index=False))
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    severity: Mapped[str | None] = mapped_column(String(30))
    source: Mapped[str | None] = mapped_column(String(80))
    verification_status: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (Index("ix_traffic_incidents_location", "location", postgresql_using="gist"),)


class RouteRequest(Base):
    __tablename__ = "route_requests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    origin_place_id: Mapped[str | None] = mapped_column(String(200))
    destination_place_id: Mapped[str | None] = mapped_column(String(200))
    departure_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    travel_mode: Mapped[str] = mapped_column(String(20), nullable=False, server_default="DRIVE")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class TrafficPrediction(Base):
    __tablename__ = "traffic_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    road_segment_id: Mapped[int] = mapped_column(ForeignKey("road_segments.id"), nullable=False, index=True)
    prediction_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    forecast_horizon: Mapped[int] = mapped_column(Integer, nullable=False)
    predicted_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False)
    predicted_congestion: Mapped[str | None] = mapped_column(String(40))
    confidence: Mapped[float | None] = mapped_column(Float)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)

    __table_args__ = (
        UniqueConstraint(
            "road_segment_id",
            "prediction_timestamp",
            "forecast_horizon",
            "model_version",
            name="uq_traffic_predictions_segment_time_horizon_model",
        ),
        Index("ix_traffic_predictions_segment_time", "road_segment_id", "prediction_timestamp"),
    )


class ModelExperiment(Base):
    __tablename__ = "model_experiments"

    experiment_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    dataset_version: Mapped[str | None] = mapped_column(String(80))
    training_parameters: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    epochs: Mapped[int | None] = mapped_column(Integer)
    validation_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    test_metrics: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model_path: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    __table_args__ = (
        Index(
            "ix_knowledge_documents_embedding_vector",
            "embedding_vector",
            postgresql_using="ivfflat",
            postgresql_ops={"embedding_vector": "vector_cosine_ops"},
            postgresql_with={"lists": 100},
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_name: Mapped[str] = mapped_column(String(255), nullable=False)
    document_source: Mapped[str | None] = mapped_column(String(255))
    publication_date: Mapped[date | None] = mapped_column(Date)
    document_content: Mapped[str] = mapped_column(Text, nullable=False)
    # JSONB embedding kept for backward compatibility with the in-app fallback.
    embedding: Mapped[list[float] | None] = mapped_column(JSONB)
    # Native pgvector column used for fast cosine similarity search.
    embedding_vector: Mapped[list[float] | None] = mapped_column(Vector(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
