"""Enable pgvector and add native vector column to knowledge_documents

Revision ID: 0003_pgvector_embedding
Revises: 0002_road_segment_source
Create Date: 2026-12-15

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0003_pgvector_embedding"
down_revision: Union[str, None] = "0002_road_segment_source"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMBEDDING_DIM = 512


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "knowledge_documents",
        sa.Column("embedding_vector", Vector(EMBEDDING_DIM), nullable=True),
    )
    # IVFFlat approximate nearest-neighbour index for cosine similarity search.
    op.create_index(
        "ix_knowledge_documents_embedding_vector",
        "knowledge_documents",
        ["embedding_vector"],
        postgresql_using="ivfflat",
        postgresql_ops={"embedding_vector": "vector_cosine_ops"},
        postgresql_with={"lists": 100},
    )


def downgrade() -> None:
    op.drop_index("ix_knowledge_documents_embedding_vector", table_name="knowledge_documents")
    op.drop_column("knowledge_documents", "embedding_vector")
    op.execute("DROP EXTENSION IF EXISTS vector")
