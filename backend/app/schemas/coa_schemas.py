"""Pydantic schemas for Chart of Accounts operations."""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime


class AccountBase(BaseModel):
    account_code: str
    description: str
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    metadata_json: Optional[Dict[str, Any]] = None


class AccountResponse(BaseModel):
    id: str
    file_id: str
    account_code: str
    description: str
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    hierarchy_level: int = 0
    sort_order: int = 0
    is_parent: bool = False
    sync_status: str = "synced"
    mapping_count: int = 0
    row_index: int = 0
    metadata_json: Optional[Dict[str, Any]] = None
    affected_mappings_count: Optional[int] = None
    affected_sessions: Optional[List[Dict[str, Any]]] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AccountTreeNodeResponse(BaseModel):
    id: str
    file_id: str
    account_code: str
    description: str
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    depth: int = 0
    sort_order: int = 0
    is_parent: bool = False
    is_leaf: bool = True
    child_count: int = 0
    sync_status: str = "synced"
    mapping_count: int = 0
    updated_at: Optional[datetime] = None
    children: List["AccountTreeNodeResponse"] = []

    model_config = {"from_attributes": True}

AccountTreeNodeResponse.model_rebuild()


class AccountTreeResponse(BaseModel):
    accounts: List[AccountTreeNodeResponse]
    total: int
    max_depth: int


class CreateAccountRequest(BaseModel):
    account_code: str
    description: str
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    sort_order: Optional[int] = None
    metadata_json: Optional[Dict[str, Any]] = None


class PatchAccountRequest(BaseModel):
    description: Optional[str] = None
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    sort_order: Optional[int] = None


class ReorderItem(BaseModel):
    account_code: str
    sort_order: int


class ReorderRequest(BaseModel):
    reorders: List[ReorderItem]


class AccountUpdateRequest(BaseModel):
    account_code: Optional[str] = None
    description: Optional[str] = None
    account_type: Optional[str] = None
    parent_code: Optional[str] = None
    metadata_json: Optional[Dict[str, Any]] = None


class AccountTreeNode(BaseModel):
    id: str
    account_code: str
    description: str
    account_type: Optional[str] = None
    hierarchy_level: int = 0
    is_parent: bool = False
    sync_status: str = "synced"
    mapping_count: int = 0
    updated_at: datetime
    children: List["AccountTreeNode"] = []

    model_config = {"from_attributes": True}


class AccountVersionResponse(BaseModel):
    id: str
    version_number: int
    changes_json: Dict[str, Any]
    snapshot_json: Optional[Dict[str, Any]] = None
    created_by: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class InlineEditRequest(BaseModel):
    field_name: str
    old_value: Optional[str] = None
    new_value: str


class BulkAccountsResponse(BaseModel):
    accounts: List[AccountResponse]
    total: int
    page: int = 1
    page_size: int = 100
    has_more: bool = False
