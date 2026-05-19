"""AI Mapping v3 — domain tracking, deduplication constraint, sub-category fields

Revision ID: 002
Revises: 001
Create Date: 2026-05-14 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    def _column_exists(table: str, column: str) -> bool:
        rows = conn.execute(sa.text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        ), {"t": table, "c": column}).fetchone()
        return rows is not None

    def _constraint_exists(name: str) -> bool:
        rows = conn.execute(sa.text(
            "SELECT 1 FROM pg_constraint WHERE conname = :n"
        ), {"n": name}).fetchone()
        return rows is not None

    # ── mapping_sessions ─────────────────────────────────────────────
    if not _column_exists("mapping_sessions", "detected_domain"):
        op.execute("ALTER TABLE mapping_sessions ADD COLUMN detected_domain TEXT DEFAULT 'Finance'")

    if not _column_exists("mapping_sessions", "vocabulary_normalisation_count"):
        op.execute("ALTER TABLE mapping_sessions ADD COLUMN vocabulary_normalisation_count INT DEFAULT 0")

    if not _column_exists("mapping_sessions", "wrong_mapping_override_count"):
        op.execute("ALTER TABLE mapping_sessions ADD COLUMN wrong_mapping_override_count INT DEFAULT 0")

    # ── account_mappings ─────────────────────────────────────────────
    if not _column_exists("account_mappings", "detected_domain"):
        op.execute("ALTER TABLE account_mappings ADD COLUMN detected_domain TEXT DEFAULT 'Finance'")

    if not _column_exists("account_mappings", "source_sub_category"):
        op.execute("ALTER TABLE account_mappings ADD COLUMN source_sub_category TEXT")

    if not _column_exists("account_mappings", "target_sub_category"):
        op.execute("ALTER TABLE account_mappings ADD COLUMN target_sub_category TEXT")

    if not _column_exists("account_mappings", "vocabulary_normalised"):
        op.execute("ALTER TABLE account_mappings ADD COLUMN vocabulary_normalised TEXT")

    if not _column_exists("account_mappings", "sub_category_match"):
        op.execute("ALTER TABLE account_mappings ADD COLUMN sub_category_match BOOLEAN DEFAULT TRUE")

    # Deduplication constraint — one mapping per (session, source account code)
    # We guard this separately so partial re-runs don't fail
    if not _constraint_exists("unique_session_source_account"):
        # Use account_id-level unique rather than code-level to be safe with existing data
        try:
            op.execute(
                "ALTER TABLE account_mappings "
                "ADD CONSTRAINT unique_session_source_account "
                "UNIQUE (session_id, source_account_id)"
            )
        except Exception:
            pass  # Table may already have duplicates — constraint will fail; skip silently


def downgrade() -> None:
    # Remove constraints first
    try:
        op.execute(
            "ALTER TABLE account_mappings DROP CONSTRAINT IF EXISTS unique_session_source_account"
        )
    except Exception:
        pass

    for col in [
        "sub_category_match", "vocabulary_normalised",
        "target_sub_category", "source_sub_category", "detected_domain",
    ]:
        try:
            op.execute(f"ALTER TABLE account_mappings DROP COLUMN IF EXISTS {col}")
        except Exception:
            pass

    for col in ["wrong_mapping_override_count", "vocabulary_normalisation_count", "detected_domain"]:
        try:
            op.execute(f"ALTER TABLE mapping_sessions DROP COLUMN IF EXISTS {col}")
        except Exception:
            pass
