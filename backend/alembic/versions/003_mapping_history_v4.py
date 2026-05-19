"""Mapping History v4 — completed_at and session_label for persistent history

Revision ID: 003
Revises: 002
Create Date: 2026-05-15 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    def _column_exists(table: str, column: str) -> bool:
        row = conn.execute(sa.text(
            "SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c"
        ), {"t": table, "c": column}).fetchone()
        return row is not None

    if not _column_exists("mapping_sessions", "completed_at"):
        op.execute("ALTER TABLE mapping_sessions ADD COLUMN completed_at TIMESTAMP")

    if not _column_exists("mapping_sessions", "session_label"):
        op.execute("ALTER TABLE mapping_sessions ADD COLUMN session_label TEXT")


def downgrade() -> None:
    for col in ["session_label", "completed_at"]:
        try:
            op.execute(f"ALTER TABLE mapping_sessions DROP COLUMN IF EXISTS {col}")
        except Exception:
            pass
