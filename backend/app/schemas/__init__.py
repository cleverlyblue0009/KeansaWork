"""Pydantic schemas for file operations."""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class FileUploadResponse(BaseModel):
    id: str
    filename: str
    original_filename: str
    file_type: str
    file_size: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FileListItem(BaseModel):
    id: str
    filename: str
    original_filename: str
    file_type: str
    file_size: int
    status: str
    row_count: int
    source_type: str
    schema_info: Optional[Dict[str, Any]] = None
    processing_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FileDetailResponse(BaseModel):
    id: str
    filename: str
    original_filename: str
    file_type: str
    file_size: int
    status: str
    row_count: int
    source_type: str
    schema_info: Optional[Dict[str, Any]] = None
    processing_error: Optional[str] = None
    workspace_id: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class FileProcessingStatus(BaseModel):
    file_id: str
    status: str
    progress: float = 0.0
    row_count: int = 0
    message: str = ""
