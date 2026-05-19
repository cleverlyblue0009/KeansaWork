"""Mapping session, account mapping, and review models."""
import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Integer, JSON, ForeignKey, Text, Float
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class MappingSession(Base):
    __tablename__ = "mapping_sessions"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True
    )
    source_file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("uploaded_files.id"), nullable=False
    )
    target_file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("uploaded_files.id"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(
        String(50), default="draft"
    )  # draft, mapping, review, approved, exported
    total_accounts: Mapped[int] = mapped_column(Integer, default=0)
    mapped_count: Mapped[int] = mapped_column(Integer, default=0)
    auto_mapped_count: Mapped[int] = mapped_column(Integer, default=0)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    unresolved_count: Mapped[int] = mapped_column(Integer, default=0)
    detected_domain: Mapped[str] = mapped_column(String(50), nullable=True)
    session_label: Mapped[str] = mapped_column(String(255), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    created_by: Mapped[str] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    source_file = relationship("UploadedFile", foreign_keys=[source_file_id])
    target_file = relationship("UploadedFile", foreign_keys=[target_file_id])
    mappings = relationship("AccountMapping", back_populates="session", cascade="all, delete-orphan")


class AccountMapping(Base):
    __tablename__ = "account_mappings"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("mapping_sessions.id"), nullable=False, index=True
    )
    source_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chart_of_accounts.id"), nullable=False, index=True
    )
    target_account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chart_of_accounts.id"), nullable=True
    )
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    similarity_score: Mapped[float] = mapped_column(Float, default=0.0)
    status: Mapped[str] = mapped_column(
        String(50), default="pending"
    )  # pending, auto_accepted, review, approved, rejected, unresolved, stale
    ai_reasoning: Mapped[str] = mapped_column(Text, nullable=True)
    mapped_by: Mapped[str] = mapped_column(
        String(20), default="ai"
    )  # ai, manual, hybrid
    candidate_matches: Mapped[dict] = mapped_column(JSON, nullable=True)  # Top-5 candidates
    is_stale: Mapped[bool] = mapped_column(default=False)  # True when source/target edited
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    session = relationship("MappingSession", back_populates="mappings")
    source_account = relationship(
        "ChartOfAccounts",
        foreign_keys=[source_account_id],
        back_populates="source_mappings",
    )
    target_account = relationship(
        "ChartOfAccounts",
        foreign_keys=[target_account_id],
        back_populates="target_mappings",
    )
    reviews = relationship("MappingReview", back_populates="mapping", cascade="all, delete-orphan")
    reasoning_logs = relationship("AIReasoningLog", back_populates="mapping")


class MappingReview(Base):
    __tablename__ = "mapping_reviews"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    mapping_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("account_mappings.id"), nullable=False, index=True
    )
    reviewer_id: Mapped[str] = mapped_column(String(36), nullable=True)
    decision: Mapped[str] = mapped_column(
        String(20), nullable=False
    )  # approved, rejected, remapped
    comment: Mapped[str] = mapped_column(Text, nullable=True)
    previous_target_id: Mapped[str] = mapped_column(String(36), nullable=True)
    new_target_id: Mapped[str] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Relationships
    mapping = relationship("AccountMapping", back_populates="reviews")
