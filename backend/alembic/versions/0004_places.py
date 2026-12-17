"""Add the places table for map landmarks

Revision ID: 0004_places
Revises: 0003_pgvector_embedding
Create Date: 2026-12-18

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_places"
down_revision: Union[str, None] = "0003_pgvector_embedding"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "places",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("osm_type", sa.String(length=16), nullable=False),
        sa.Column("osm_id", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("city", sa.String(length=80), nullable=True),
        sa.Column("data_source", sa.String(length=80), nullable=True),
        sa.UniqueConstraint("osm_type", "osm_id", name="uq_places_osm"),
    )
    op.create_index("ix_places_category", "places", ["category"])
    op.create_index("ix_places_bounds", "places", ["latitude", "longitude"])


def downgrade() -> None:
    op.drop_index("ix_places_bounds", table_name="places")
    op.drop_index("ix_places_category", table_name="places")
    op.drop_table("places")
