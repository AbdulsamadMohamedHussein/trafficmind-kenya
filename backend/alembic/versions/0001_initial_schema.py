"""Initial TrafficMind schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-14

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    op.create_table(
        "road_segments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("road_name", sa.String(length=160), nullable=False),
        sa.Column("road_type", sa.String(length=80), nullable=True),
        sa.Column("road_class", sa.String(length=40), nullable=True),
        sa.Column("length_km", sa.Float(), nullable=True),
        sa.Column("speed_limit_kmh", sa.Float(), nullable=True),
        sa.Column("capacity_estimate", sa.Integer(), nullable=True),
        sa.Column("geometry", Geometry("LINESTRING", srid=4326, spatial_index=False), nullable=True),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("county", sa.String(length=80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_road_segments_road_name", "road_segments", ["road_name"])
    op.create_index("ix_road_segments_city", "road_segments", ["city"])
    op.create_index("ix_road_segments_county", "road_segments", ["county"])
    op.create_index("ix_road_segments_geometry", "road_segments", ["geometry"], postgresql_using="gist")

    op.create_table(
        "traffic_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("road_segment_id", sa.Integer(), sa.ForeignKey("road_segments.id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("average_speed_kmh", sa.Float(), nullable=True),
        sa.Column("vehicle_count", sa.Integer(), nullable=True),
        sa.Column("occupancy", sa.Float(), nullable=True),
        sa.Column("congestion_level", sa.String(length=40), nullable=True),
        sa.Column("data_source", sa.String(length=80), nullable=True),
        sa.Column("quality_flag", sa.String(length=40), nullable=True),
        sa.UniqueConstraint(
            "road_segment_id",
            "observed_at",
            "data_source",
            name="uq_traffic_observations_segment_time_source",
        ),
    )
    op.create_index("ix_traffic_observations_observed_at", "traffic_observations", ["observed_at"])
    op.create_index(
        "ix_traffic_observations_segment_time",
        "traffic_observations",
        ["road_segment_id", "observed_at"],
    )

    op.create_table(
        "weather_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("rainfall_mm", sa.Float(), nullable=True),
        sa.Column("humidity_percent", sa.Float(), nullable=True),
        sa.Column("wind_speed_kmh", sa.Float(), nullable=True),
        sa.Column("visibility_km", sa.Float(), nullable=True),
        sa.Column("weather_code", sa.Integer(), nullable=True),
        sa.Column("data_source", sa.String(length=80), nullable=True),
    )
    op.create_index("ix_weather_observations_observed_at", "weather_observations", ["observed_at"])

    op.create_table(
        "traffic_incidents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("incident_type", sa.String(length=60), nullable=False),
        sa.Column("road_segment_id", sa.Integer(), sa.ForeignKey("road_segments.id"), nullable=True),
        sa.Column("location", Geometry("POINT", srid=4326, spatial_index=False), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("severity", sa.String(length=30), nullable=True),
        sa.Column("source", sa.String(length=80), nullable=True),
        sa.Column("verification_status", sa.String(length=40), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
    )
    op.create_index("ix_traffic_incidents_road_segment_id", "traffic_incidents", ["road_segment_id"])
    op.create_index("ix_traffic_incidents_reported_at", "traffic_incidents", ["reported_at"])
    op.create_index("ix_traffic_incidents_location", "traffic_incidents", ["location"], postgresql_using="gist")

    op.create_table(
        "route_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("origin_place_id", sa.String(length=200), nullable=True),
        sa.Column("destination_place_id", sa.String(length=200), nullable=True),
        sa.Column("departure_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("travel_mode", sa.String(length=20), nullable=False, server_default="DRIVE"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    op.create_table(
        "traffic_predictions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("road_segment_id", sa.Integer(), sa.ForeignKey("road_segments.id"), nullable=False),
        sa.Column("prediction_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("forecast_horizon", sa.Integer(), nullable=False),
        sa.Column("predicted_speed_kmh", sa.Float(), nullable=False),
        sa.Column("predicted_congestion", sa.String(length=40), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("model_version", sa.String(length=80), nullable=False),
        sa.UniqueConstraint(
            "road_segment_id",
            "prediction_timestamp",
            "forecast_horizon",
            "model_version",
            name="uq_traffic_predictions_segment_time_horizon_model",
        ),
    )
    op.create_index("ix_traffic_predictions_road_segment_id", "traffic_predictions", ["road_segment_id"])
    op.create_index("ix_traffic_predictions_prediction_timestamp", "traffic_predictions", ["prediction_timestamp"])
    op.create_index(
        "ix_traffic_predictions_segment_time",
        "traffic_predictions",
        ["road_segment_id", "prediction_timestamp"],
    )

    op.create_table(
        "model_experiments",
        sa.Column("experiment_id", sa.String(length=80), primary_key=True),
        sa.Column("model_name", sa.String(length=120), nullable=False),
        sa.Column("dataset_version", sa.String(length=80), nullable=True),
        sa.Column("training_parameters", postgresql.JSONB(), nullable=True),
        sa.Column("epochs", sa.Integer(), nullable=True),
        sa.Column("validation_metrics", postgresql.JSONB(), nullable=True),
        sa.Column("test_metrics", postgresql.JSONB(), nullable=True),
        sa.Column("model_path", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("document_name", sa.String(length=255), nullable=False),
        sa.Column("document_source", sa.String(length=255), nullable=True),
        sa.Column("publication_date", sa.Date(), nullable=True),
        sa.Column("document_content", sa.Text(), nullable=False),
        sa.Column("embedding", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("knowledge_documents")
    op.drop_table("model_experiments")
    op.drop_index("ix_traffic_predictions_segment_time", table_name="traffic_predictions")
    op.drop_index("ix_traffic_predictions_prediction_timestamp", table_name="traffic_predictions")
    op.drop_index("ix_traffic_predictions_road_segment_id", table_name="traffic_predictions")
    op.drop_table("traffic_predictions")
    op.drop_table("route_requests")
    op.drop_index("ix_traffic_incidents_location", table_name="traffic_incidents")
    op.drop_index("ix_traffic_incidents_reported_at", table_name="traffic_incidents")
    op.drop_index("ix_traffic_incidents_road_segment_id", table_name="traffic_incidents")
    op.drop_table("traffic_incidents")
    op.drop_index("ix_weather_observations_observed_at", table_name="weather_observations")
    op.drop_table("weather_observations")
    op.drop_index("ix_traffic_observations_segment_time", table_name="traffic_observations")
    op.drop_index("ix_traffic_observations_observed_at", table_name="traffic_observations")
    op.drop_table("traffic_observations")
    op.drop_index("ix_road_segments_geometry", table_name="road_segments")
    op.drop_index("ix_road_segments_county", table_name="road_segments")
    op.drop_index("ix_road_segments_city", table_name="road_segments")
    op.drop_index("ix_road_segments_road_name", table_name="road_segments")
    op.drop_table("road_segments")
