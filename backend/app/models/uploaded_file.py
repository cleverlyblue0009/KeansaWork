"""Uploaded file model with processing status tracking."""
import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Integer, JSON, BigInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship  # relationship kept for accounts
from app.database import Base


class UploadedFile(Base):
    __tablename__ = "uploaded_files"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    workspace_id: Mapped[str] = mapped_column(
        String(36), nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    file_type: Mapped[str] = mapped_column(String(20), nullable=False)  # csv, xlsx, xls
    file_size: Mapped[int] = mapped_column(BigInteger, default=0)
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(
        String(50), default="pending"
    )  # pending, processing, ready, error
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    schema_info: Mapped[dict] = mapped_column(JSON, nullable=True)  # Detected column schema
    source_type: Mapped[str] = mapped_column(
        String(50), default="upload"
    )  # upload, onelake, fabric, oracle
    processing_error: Mapped[str] = mapped_column(String(2000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    accounts = relationship("ChartOfAccounts", back_populates="file", cascade="all, delete-orphan")
