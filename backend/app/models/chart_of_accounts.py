"""Chart of Accounts and version tracking models."""
import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Integer, JSON, ForeignKey, Text, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class ChartOfAccounts(Base):
    __tablename__ = "chart_of_accounts"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("uploaded_files.id"), nullable=False, index=True
    )
    account_code: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    account_type: Mapped[str] = mapped_column(
        String(20), nullable=True
    )  # BS (Balance Sheet), PL (Profit & Loss)
    parent_code: Mapped[str] = mapped_column(String(50), nullable=True, index=True)
    hierarchy_level: Mapped[int] = mapped_column(Integer, default=0)
    is_parent: Mapped[bool] = mapped_column(default=False)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=True)
    sync_status: Mapped[str] = mapped_column(
        String(20), default="synced"
    )  # synced, stale, conflict
    mapping_count: Mapped[int] = mapped_column(Integer, default=0)
    row_index: Mapped[int] = mapped_column(Integer, default=0)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)  # Position among siblings for display ordering
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    file = relationship("UploadedFile", back_populates="accounts")
    versions = relationship("COAVersion", back_populates="account", cascade="all, delete-orphan")
    embedding = relationship("EmbeddingVector", back_populates="account", uselist=False)
    source_mappings = relationship(
        "AccountMapping",
        foreign_keys="AccountMapping.source_account_id",
        back_populates="source_account",
    )
    target_mappings = relationship(
        "AccountMapping",
        foreign_keys="AccountMapping.target_account_id",
        back_populates="target_account",
    )
    change_history = relationship("ChangeHistory", back_populates="account")


class COAVersion(Base):
    __tablename__ = "coa_versions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chart_of_accounts.id"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    changes_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    snapshot_json: Mapped[dict] = mapped_column(JSON, nullable=True)  # Full snapshot of account at version
    created_by: Mapped[str] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    account = relationship("ChartOfAccounts", back_populates="versions")
