"""Add sort_order to chart_of_accounts for hierarchical tree display.

Revision ID: 005
Revises: 004
Create Date: 2026-05-19 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    def _column_exists(table: str, column: str) -> bool:
        r = conn.execute(sa.text(
            "SELECT EXISTS (SELECT 1 FROM information_schema.columns "
            "WHERE table_name = :t AND column_name = :c)"
        ), {"t": table, "c": column})
        return r.scalar()

    if not _column_exists("chart_of_accounts", "sort_order"):
        conn.execute(sa.text(
            "ALTER TABLE chart_of_accounts ADD COLUMN sort_order INTEGER DEFAULT 0 NOT NULL"
        ))
        # Initialise sort_order from row_index so existing data is ordered correctly
        conn.execute(sa.text(
            "UPDATE chart_of_accounts SET sort_order = row_index"
        ))
        conn.execute(sa.text(
            "CREATE INDEX IF NOT EXISTS ix_coa_file_sort "
            "ON chart_of_accounts (file_id, sort_order)"
        ))


def downgrade() -> None:
    conn = op.get_bind()
    conn.execute(sa.text("DROP INDEX IF EXISTS ix_coa_file_sort"))
    conn.execute(sa.text(
        "ALTER TABLE chart_of_accounts DROP COLUMN IF EXISTS sort_order"
    ))
