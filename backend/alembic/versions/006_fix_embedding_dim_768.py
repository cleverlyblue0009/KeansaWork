"""Fix embedding_vectors column from vector(384) to vector(768) for all-mpnet-base-v2.

pgvector does not support ALTER COLUMN TYPE for vector columns.
We must drop + recreate the column. All existing 384-dim rows are deleted.

Revision ID: 006
Revises: 005
Create Date: 2026-05-19 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    # Check current dimension
    row = conn.execute(sa.text(
        "SELECT pg_catalog.format_type(a.atttypid, a.atttypmod) "
        "FROM pg_attribute a "
        "WHERE a.attrelid = 'embedding_vectors'::regclass AND a.attname = 'embedding'"
    )).fetchone()

    if row and row[0] == "vector(768)":
        return  # Already correct, skip

    # Drop known index names (avoid pkey which cannot be dropped via DROP INDEX)
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_embedding_vectors_embedding"))
    conn.execute(sa.text("DROP INDEX IF EXISTS embedding_vectors_embedding_idx"))

    # Delete all 384-dim rows (incompatible with 768-dim model)
    conn.execute(sa.text("DELETE FROM embedding_vectors"))

    # Drop and re-add column — the only reliable way to change pgvector dimension
    conn.execute(sa.text("ALTER TABLE embedding_vectors DROP COLUMN embedding"))
    conn.execute(sa.text("ALTER TABLE embedding_vectors ADD COLUMN embedding vector(768)"))

    # Recreate index using hnsw (works on empty tables, unlike ivfflat which needs ≥ lists rows)
    conn.execute(sa.text(
        "CREATE INDEX ix_embedding_vectors_embedding "
        "ON embedding_vectors USING hnsw (embedding vector_cosine_ops)"
    ))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_embedding_vectors_embedding"))
    conn.execute(sa.text("DELETE FROM embedding_vectors"))
    conn.execute(sa.text("ALTER TABLE embedding_vectors DROP COLUMN embedding"))
    conn.execute(sa.text("ALTER TABLE embedding_vectors ADD COLUMN embedding vector(384) NOT NULL"))
