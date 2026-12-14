"""Add OSM provenance columns to road_segments

Revision ID: 0002_road_segment_source
Revises: 0001_initial_schema
Create Date: 2026-12-15

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_road_segment_source"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("road_segments", sa.Column("osm_way_id", sa.BigInteger(), nullable=True))
    op.add_column("road_segments", sa.Column("data_source", sa.String(length=80), nullable=True))
    op.create_unique_constraint("uq_road_segments_osm_way_id", "road_segments", ["osm_way_id"])


def downgrade() -> None:
    op.drop_constraint("uq_road_segments_osm_way_id", "road_segments", type_="unique")
    op.drop_column("road_segments", "data_source")
    op.drop_column("road_segments", "osm_way_id")
