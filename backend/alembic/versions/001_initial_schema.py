"""Initial schema — all tables

Revision ID: 001
Revises:
Create Date: 2025-01-01 00:00:00.000000
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _tables(conn) -> set:
    """Return set of existing table names."""
    return set(sa.inspect(conn).get_table_names())


def _indexes(conn, table: str) -> set:
    """Return set of existing index names for a table."""
    return {i["name"] for i in sa.inspect(conn).get_indexes(table)}


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    conn = op.get_bind()
    existing = _tables(conn)

    if "workspaces" not in existing:
        op.create_table(
            "workspaces",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("slug", sa.String(100), nullable=False, unique=True),
            sa.Column("description", sa.Text, nullable=True),
            sa.Column("settings_json", sa.JSON, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "users" not in existing:
        op.create_table(
            "users",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=True),
            sa.Column("email", sa.String(255), nullable=False, unique=True),
            sa.Column("username", sa.String(100), nullable=False, unique=True),
            sa.Column("hashed_password", sa.String(255), nullable=False),
            sa.Column("role", sa.String(20), nullable=False, default="user"),
            sa.Column("is_active", sa.Boolean, nullable=False, default=True),
            sa.Column("last_login", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "uploaded_files" not in existing:
        op.create_table(
            "uploaded_files",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("filename", sa.String(500), nullable=False),
            sa.Column("original_filename", sa.String(500), nullable=False),
            sa.Column("file_type", sa.String(10), nullable=False),
            sa.Column("file_size", sa.Integer, nullable=False),
            sa.Column("storage_path", sa.String(1000), nullable=True),
            sa.Column("status", sa.String(20), nullable=False, default="pending"),
            sa.Column("source_type", sa.String(50), nullable=False, default="upload"),
            sa.Column("row_count", sa.Integer, nullable=False, default=0),
            sa.Column("schema_info", sa.JSON, nullable=True),
            sa.Column("processing_error", sa.Text, nullable=True),
            sa.Column("column_mapping", sa.JSON, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "chart_of_accounts" not in existing:
        op.create_table(
            "chart_of_accounts",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("file_id", sa.String(36), sa.ForeignKey("uploaded_files.id", ondelete="CASCADE"), nullable=False),
            sa.Column("account_code", sa.String(100), nullable=False),
            sa.Column("description", sa.Text, nullable=False),
            sa.Column("account_type", sa.String(50), nullable=True),
            sa.Column("parent_code", sa.String(100), nullable=True),
            sa.Column("hierarchy_level", sa.Integer, nullable=False, default=0),
            sa.Column("is_parent", sa.Boolean, nullable=False, default=False),
            sa.Column("sync_status", sa.String(20), nullable=False, default="synced"),
            sa.Column("mapping_count", sa.Integer, nullable=False, default=0),
            sa.Column("row_index", sa.Integer, nullable=False, default=0),
            sa.Column("metadata_json", sa.JSON, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )
    existing_ix = _indexes(conn, "chart_of_accounts") if "chart_of_accounts" in _tables(conn) else set()
    if "ix_coa_file_id" not in existing_ix:
        op.create_index("ix_coa_file_id", "chart_of_accounts", ["file_id"])
    if "ix_coa_account_code" not in existing_ix:
        op.create_index("ix_coa_account_code", "chart_of_accounts", ["account_code"])

    if "coa_versions" not in existing:
        op.create_table(
            "coa_versions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("chart_of_accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("version_number", sa.Integer, nullable=False),
            sa.Column("changes_json", sa.JSON, nullable=True),
            sa.Column("snapshot_json", sa.JSON, nullable=True),
            sa.Column("created_by", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )

    if "mapping_sessions" not in existing:
        op.create_table(
            "mapping_sessions",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("source_file_id", sa.String(36), sa.ForeignKey("uploaded_files.id"), nullable=False),
            sa.Column("target_file_id", sa.String(36), sa.ForeignKey("uploaded_files.id"), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("status", sa.String(50), nullable=False, default="draft"),
            sa.Column("total_accounts", sa.Integer, nullable=False, default=0),
            sa.Column("mapped_count", sa.Integer, nullable=False, default=0),
            sa.Column("auto_mapped_count", sa.Integer, nullable=False, default=0),
            sa.Column("review_count", sa.Integer, nullable=False, default=0),
            sa.Column("unresolved_count", sa.Integer, nullable=False, default=0),
            sa.Column("created_by", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "account_mappings" not in existing:
        op.create_table(
            "account_mappings",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("session_id", sa.String(36), sa.ForeignKey("mapping_sessions.id"), nullable=False),
            sa.Column("source_account_id", sa.String(36), sa.ForeignKey("chart_of_accounts.id"), nullable=False),
            sa.Column("target_account_id", sa.String(36), sa.ForeignKey("chart_of_accounts.id"), nullable=True),
            sa.Column("confidence", sa.Float, nullable=False, default=0.0),
            sa.Column("similarity_score", sa.Float, nullable=False, default=0.0),
            sa.Column("status", sa.String(50), nullable=False, default="pending"),
            sa.Column("ai_reasoning", sa.Text, nullable=True),
            sa.Column("mapped_by", sa.String(20), nullable=False, default="ai"),
            sa.Column("candidate_matches", sa.JSON, nullable=True),
            sa.Column("is_stale", sa.Boolean, nullable=False, default=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )
    existing_ix = _indexes(conn, "account_mappings") if "account_mappings" in _tables(conn) else set()
    if "ix_mappings_session_id" not in existing_ix:
        op.create_index("ix_mappings_session_id", "account_mappings", ["session_id"])
    if "ix_mappings_source_id" not in existing_ix:
        op.create_index("ix_mappings_source_id", "account_mappings", ["source_account_id"])

    if "mapping_reviews" not in existing:
        op.create_table(
            "mapping_reviews",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("mapping_id", sa.String(36), sa.ForeignKey("account_mappings.id"), nullable=False),
            sa.Column("reviewer_id", sa.String(36), nullable=True),
            sa.Column("decision", sa.String(20), nullable=False),
            sa.Column("comment", sa.Text, nullable=True),
            sa.Column("previous_target_id", sa.String(36), nullable=True),
            sa.Column("new_target_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )

    if "embedding_vectors" not in existing:
        op.create_table(
            "embedding_vectors",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("chart_of_accounts.id", ondelete="CASCADE"), nullable=False, unique=True),
            sa.Column("model_name", sa.String(100), nullable=False),
            sa.Column("semantic_document", sa.Text, nullable=True),
            sa.Column("dimensions", sa.Integer, nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )
    # Add vector column (pgvector type) — idempotent
    op.execute("ALTER TABLE embedding_vectors ADD COLUMN IF NOT EXISTS embedding vector(384)")

    if "audit_logs" not in existing:
        op.create_table(
            "audit_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("entity_type", sa.String(50), nullable=False),
            sa.Column("entity_id", sa.String(36), nullable=False),
            sa.Column("action", sa.String(50), nullable=False),
            sa.Column("changes_json", sa.JSON, nullable=True),
            sa.Column("user_id", sa.String(36), nullable=True),
            sa.Column("ip_address", sa.String(50), nullable=True),
            sa.Column("timestamp", sa.DateTime, nullable=False),
        )
    existing_ix = _indexes(conn, "audit_logs") if "audit_logs" in _tables(conn) else set()
    if "ix_audit_entity" not in existing_ix:
        op.create_index("ix_audit_entity", "audit_logs", ["entity_type", "entity_id"])

    if "change_history" not in existing:
        op.create_table(
            "change_history",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("account_id", sa.String(36), sa.ForeignKey("chart_of_accounts.id", ondelete="CASCADE"), nullable=False),
            sa.Column("field_name", sa.String(100), nullable=False),
            sa.Column("old_value", sa.Text, nullable=True),
            sa.Column("new_value", sa.Text, nullable=True),
            sa.Column("changed_by", sa.String(36), nullable=True),
            sa.Column("changed_at", sa.DateTime, nullable=False),
        )

    if "ai_reasoning_logs" not in existing:
        op.create_table(
            "ai_reasoning_logs",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("mapping_id", sa.String(36), nullable=True),
            sa.Column("agent_name", sa.String(100), nullable=False),
            sa.Column("input_json", sa.JSON, nullable=True),
            sa.Column("output_json", sa.JSON, nullable=True),
            sa.Column("model_name", sa.String(100), nullable=True),
            sa.Column("tokens_used", sa.Integer, nullable=True),
            sa.Column("duration_ms", sa.Integer, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )

    if "integration_connections" not in existing:
        op.create_table(
            "integration_connections",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("workspace_id", sa.String(36), nullable=False),
            sa.Column("name", sa.String(255), nullable=False),
            sa.Column("integration_type", sa.String(50), nullable=False),
            sa.Column("config_json", sa.JSON, nullable=True),
            sa.Column("status", sa.String(20), nullable=False, default="active"),
            sa.Column("last_sync_at", sa.DateTime, nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
        )

    if "mapping_training_data" not in existing:
        op.create_table(
            "mapping_training_data",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("source_description", sa.Text, nullable=False),
            sa.Column("source_code", sa.String(100), nullable=True),
            sa.Column("source_type", sa.String(50), nullable=True),
            sa.Column("target_description", sa.Text, nullable=False),
            sa.Column("target_code", sa.String(100), nullable=True),
            sa.Column("target_type", sa.String(50), nullable=True),
            sa.Column("confidence", sa.Float, nullable=False, default=1.0),
            sa.Column("feedback_source", sa.String(50), nullable=False, default="manual"),
            sa.Column("workspace_id", sa.String(36), nullable=True),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )


def downgrade() -> None:
    op.drop_table("mapping_training_data")
    op.drop_table("integration_connections")
    op.drop_table("ai_reasoning_logs")
    op.drop_table("change_history")
    op.drop_table("audit_logs")
    op.drop_table("embedding_vectors")
    op.drop_table("mapping_reviews")
    op.drop_table("account_mappings")
    op.drop_table("mapping_sessions")
    op.drop_table("coa_versions")
    op.drop_table("chart_of_accounts")
    op.drop_table("uploaded_files")
    op.drop_table("users")
    op.drop_table("workspaces")
