/* TypeScript types for the entire platform */

// ============================================================
// File & Upload Types
// ============================================================

export interface UploadedFile {
  id: string;
  filename: string;
  original_filename: string;
  file_type: 'csv' | 'xlsx' | 'xls';
  file_size: number;
  status: 'pending' | 'processing' | 'ready' | 'error';
  row_count: number;
  source_type: 'upload' | 'onelake' | 'fabric' | 'oracle';
  schema_info?: SchemaInfo;
  processing_error?: string;
  workspace_id: string;
  created_at: string;
  updated_at: string;
}

export interface SchemaInfo {
  columns: ColumnInfo[];
  total_rows: number;
  total_columns: number;
}

export interface ColumnInfo {
  name: string;
  dtype: string;
  non_null_count: number;
  sample_values: string[];
}

// ============================================================
// Chart of Accounts Types
// ============================================================

export interface Account {
  id: string;
  file_id: string;
  account_code: string;
  description: string;
  account_type?: 'BS' | 'PL' | string;
  parent_code?: string;
  hierarchy_level: number;
  sort_order: number;
  is_parent: boolean;
  is_leaf?: boolean;
  child_count?: number;
  sync_status: 'synced' | 'stale' | 'conflict';
  mapping_count: number;
  row_index: number;
  metadata_json?: Record<string, any>;
  created_at: string;
  updated_at: string;
}

export interface AccountTreeNode extends Account {
  depth: number;
  child_count: number;
  is_leaf: boolean;
  children: AccountTreeNode[];
}

export interface COATreeResponse {
  accounts: AccountTreeNode[];
  total: number;
  max_depth: number;
}

export interface ImpactItem {
  mapping_id: string;
  session_id: string;
  session_name: string;
  old_confidence: number;
  new_confidence: number;
  old_status: string;
  new_status: string;
  impact: 'improved' | 'stable' | 'degraded' | 'critical';
  structural_remap?: boolean;
  source_code: string;
  target_code: string;
}

export interface ImpactReport {
  account_id: string;
  account_code: string;
  change_type: string;
  old_value: string | null;
  new_value: string | null;
  affected: number;
  improved: number;
  stable: number;
  degraded: number;
  critical: number;
  items: ImpactItem[];
}

export interface AccountVersion {
  id: string;
  version_number: number;
  changes_json: {
    field: string;
    old: string | null;
    new: string;
  };
  snapshot_json?: Record<string, any>;
  created_by?: string;
  created_at: string;
}

export interface InlineEdit {
  account_id: string;
  field_name: string;
  old_value: string | null;
  new_value: string;
}

export interface BulkAccountsResponse {
  accounts: Account[];
  total: number;
  page: number;
  page_size: number;
  has_more: boolean;
}

// ============================================================
// Mapping Types
// ============================================================

export interface MappingSession {
  id: string;
  workspace_id: string;
  source_file_id: string;
  target_file_id: string;
  name: string;
  session_label?: string;
  status: 'draft' | 'mapping' | 'review' | 'approved' | 'exported';
  total_accounts: number;
  mapped_count: number;
  auto_mapped_count: number;
  review_count: number;
  unresolved_count: number;
  detected_domain?: string;
  completed_at?: string;
  created_at: string;
  updated_at: string;
}

export interface ImpactAnalysis {
  account_id: string;
  field_name: string;
  proposed_value: string;
  affected_count: number;
  will_become_stale: boolean;
  impacts: ImpactItem[];
}

export interface ImpactItem {
  mapping_id: string;
  session_id: string;
  session_name: string;
  domain?: string;
  role: 'source' | 'target';
  current_confidence: number;
  current_status: string;
  will_become_stale: boolean;
  source: { account_code: string; description: string; account_type?: string } | null;
  target: { account_code: string; description: string; account_type?: string } | null;
  proposed_change: { field: string; value: string };
}

export interface CandidateMatch {
  account_id: string;
  account_code: string;
  description: string;
  account_type?: string;
  similarity_score: number;
  rank: number;
}

export interface MappingResult {
  id: string;
  session_id: string;
  source_account_id: string;
  target_account_id?: string;
  confidence: number;
  similarity_score: number;
  status: 'pending' | 'auto_accepted' | 'review' | 'approved' | 'rejected' | 'unresolved' | 'stale';
  ai_reasoning?: string;
  mapped_by: 'ai' | 'manual' | 'hybrid';
  candidate_matches?: CandidateMatch[];
  is_stale: boolean;
  source_account?: AccountSummary;
  target_account?: AccountSummary;
  detected_domain?: string;
  source_sub_category?: string;
  target_sub_category?: string;
  vocabulary_normalised?: string;
  sub_category_match?: boolean;
  created_at: string;
  updated_at: string;
}

export interface AccountSummary {
  id: string;
  account_code: string;
  description: string;
  account_type?: string;
}

export interface MappingStats {
  total: number;
  auto_accepted: number;
  in_review: number;
  approved: number;
  rejected: number;
  unresolved: number;
  stale: number;
  average_confidence: number;
}

export interface ReviewDecision {
  decision: 'approved' | 'rejected' | 'remapped';
  comment?: string;
  new_target_id?: string;
}

// ============================================================
// AI Types
// ============================================================

export interface AIReasoningLog {
  id: string;
  agent_name: string;
  input: Record<string, any>;
  output: Record<string, any>;
  duration_ms: number;
  model: string;
  tokens: number;
  created_at: string;
}

// ============================================================
// Socket Events
// ============================================================

export type SocketEvent =
  | 'file:uploaded'
  | 'file:processing'
  | 'file:ready'
  | 'account:changed'
  | 'mapping:stale'
  | 'mapping:updated'
  | 'mapping:progress'
  | 'mapping:impact'
  | 'mapping:new_account_mapped'
  | 'mapping:account_deleted';
