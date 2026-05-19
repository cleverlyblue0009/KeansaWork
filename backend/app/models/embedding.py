"""Embedding vector model for pgvector semantic search."""
import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, ForeignKey, Integer
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
from app.database import Base


class EmbeddingVector(Base):
    __tablename__ = "embedding_vectors"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    account_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("chart_of_accounts.id"), nullable=False, unique=True, index=True
    )
    embedding = mapped_column(Vector(768), nullable=False)  # all-mpnet-base-v2 dimension
    model_name: Mapped[str] = mapped_column(String(100), default="all-mpnet-base-v2")
    semantic_document: Mapped[str] = mapped_column(String(2000), nullable=True)
    dimensions: Mapped[int] = mapped_column(Integer, default=768)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    # Relationships
    account = relationship("ChartOfAccounts", back_populates="embedding")
