"""Upgrade embedding model: 384-dim → 768-dim (all-MiniLM-L6-v2 → all-mpnet-base-v2)
   Add source_embedding column to mapping_training_data for semantic RAG retrieval.

Revision ID: 004
Revises: 003
Create Date: 2026-05-18 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    def _table_exists(table: str) -> bool:
        r = conn.execute(sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t)"
        ), {"t": table})
        return r.scalar()

    def _column_exists(table: str, column: str) -> bool:
        r = conn.execute(sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c)"
        ), {"t": table, "c": column})
        return r.scalar()

    # ── 1. Upgrade embedding_vectors: 384-dim → 768-dim ─────────────────
    if _table_exists("embedding_vectors"):
        # Drop the cosine index — it is dimension-specific
        conn.execute(sa.text(
            "DROP INDEX IF EXISTS ix_embedding_vectors_embedding"
        ))
        conn.execute(sa.text(
            "DROP INDEX IF EXISTS embedding_vectors_embedding_idx"
        ))

        # Delete stale 384-dim vectors — they will be regenerated on next mapping run
        conn.execute(sa.text("DELETE FROM embedding_vectors"))

        # Swap the column type to vector(768)
        # Cannot ALTER TYPE vector(384)→vector(768) in-place with pgvector;
        # drop + add is the safe path.
        conn.execute(sa.text(
            "ALTER TABLE embedding_vectors DROP COLUMN IF EXISTS embedding"
        ))
        conn.execute(sa.text(
            "ALTER TABLE embedding_vectors ADD COLUMN embedding vector(768)"
        ))

        # Recreate the IVFFlat cosine index for the new dimension
        conn.execute(sa.text(
            "CREATE INDEX IF NOT EXISTS ix_embedding_vectors_embedding "
            "ON embedding_vectors USING ivfflat (embedding vector_cosine_ops) "
            "WITH (lists = 100)"
        ))

    # ── 2. Add source_embedding column to mapping_training_data ──────────
    if _table_exists("mapping_training_data"):
        if not _column_exists("mapping_training_data", "source_embedding"):
            conn.execute(sa.text(
                "ALTER TABLE mapping_training_data "
                "ADD COLUMN source_embedding vector(768)"
            ))
            # Partial index — only rows that have an embedding (populated incrementally)
            conn.execute(sa.text(
                "CREATE INDEX IF NOT EXISTS ix_rag_source_embedding "
                "ON mapping_training_data USING ivfflat (source_embedding vector_cosine_ops) "
                "WITH (lists = 10) "
                "WHERE source_embedding IS NOT NULL"
            ))


def downgrade() -> None:
    conn = op.get_bind()

    def _table_exists(table: str) -> bool:
        r = conn.execute(sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :t)"
        ), {"t": table})
        return r.scalar()

    if _table_exists("embedding_vectors"):
        conn.execute(sa.text("DROP INDEX IF EXISTS ix_embedding_vectors_embedding"))
        conn.execute(sa.text("DELETE FROM embedding_vectors"))
        conn.execute(sa.text("ALTER TABLE embedding_vectors DROP COLUMN IF EXISTS embedding"))
        conn.execute(sa.text("ALTER TABLE embedding_vectors ADD COLUMN embedding vector(384)"))
        conn.execute(sa.text(
            "CREATE INDEX IF NOT EXISTS ix_embedding_vectors_embedding "
            "ON embedding_vectors USING ivfflat (embedding vector_cosine_ops) "
            "WITH (lists = 100)"
        ))

    if _table_exists("mapping_training_data"):
        conn.execute(sa.text("DROP INDEX IF EXISTS ix_rag_source_embedding"))
        conn.execute(sa.text(
            "ALTER TABLE mapping_training_data DROP COLUMN IF EXISTS source_embedding"
        ))
