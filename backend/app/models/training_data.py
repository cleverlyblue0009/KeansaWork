"""RAG training data model — stores human-approved mappings as few-shot examples."""
import uuid
from datetime import datetime
from sqlalchemy import String, DateTime, Float, Text
from sqlalchemy.orm import Mapped, mapped_column
from app.database import Base


class MappingTrainingData(Base):
    __tablename__ = "mapping_training_data"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    source_description: Mapped[str] = mapped_column(Text, nullable=False)
    source_code: Mapped[str] = mapped_column(String(100), nullable=True)
    source_type: Mapped[str] = mapped_column(String(50), nullable=True)
    target_description: Mapped[str] = mapped_column(Text, nullable=False)
    target_code: Mapped[str] = mapped_column(String(100), nullable=True)
    target_type: Mapped[str] = mapped_column(String(50), nullable=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    feedback_source: Mapped[str] = mapped_column(
        String(50), default="manual"
    )  # manual, approved_session, remapped
    workspace_id: Mapped[str] = mapped_column(String(36), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
