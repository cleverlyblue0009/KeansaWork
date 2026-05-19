"""Pydantic schemas for mapping operations."""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class CreateMappingSessionRequest(BaseModel):
    source_file_id: str
    target_file_id: str
    name: str
    workspace_id: str = "default"


class MappingSessionResponse(BaseModel):
    id: str
    workspace_id: str
    source_file_id: str
    target_file_id: str
    name: str
    session_label: Optional[str] = None
    status: str
    total_accounts: int
    mapped_count: int
    auto_mapped_count: int
    review_count: int
    unresolved_count: int
    detected_domain: Optional[str] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MappingSessionDetail(MappingSessionResponse):
    source_file: Optional[Dict[str, Any]] = None
    target_file: Optional[Dict[str, Any]] = None


class RenameSessionRequest(BaseModel):
    session_label: str = Field(..., min_length=1, max_length=255)


class CandidateMatch(BaseModel):
    account_id: str
    account_code: str
    description: str
    account_type: Optional[str] = None
    similarity_score: float
    rank: int


class MappingResultResponse(BaseModel):
    id: str
    session_id: str
    source_account_id: str
    target_account_id: Optional[str] = None
    confidence: float
    similarity_score: float
    status: str
    ai_reasoning: Optional[str] = None
    mapped_by: str
    candidate_matches: Optional[List[CandidateMatch]] = None
    is_stale: bool = False
    source_account: Optional[Dict[str, Any]] = None
    target_account: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ManualMappingRequest(BaseModel):
    target_account_id: str
    comment: Optional[str] = None


class ReviewDecisionRequest(BaseModel):
    decision: str  # approved, rejected, remapped
    comment: Optional[str] = None
    new_target_id: Optional[str] = None


class MappingReviewResponse(BaseModel):
    id: str
    mapping_id: str
    reviewer_id: Optional[str] = None
    decision: str
    comment: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class RunAIMappingRequest(BaseModel):
    """Request to run AI mapping on a session."""
    force_remap: bool = False   # If true, re-map even already mapped accounts
    domain: Optional[str] = None  # None = auto-detect; or one of Finance/SupplyChain/Pharma/HR/IT/Healthcare/Generic


class MappingExportRequest(BaseModel):
    format: str = "csv"  # csv, xlsx, json


class BulkMappingAction(BaseModel):
    mapping_ids: List[str]
    action: str  # accept_all, reject_all, send_to_review


class MappingStatsResponse(BaseModel):
    total: int
    auto_accepted: int
    in_review: int
    approved: int
    rejected: int
    unresolved: int
    stale: int
    average_confidence: float
