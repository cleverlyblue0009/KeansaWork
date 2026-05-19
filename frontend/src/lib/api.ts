/* API client for backend communication */
const API_BASE = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000';

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...options?.headers },
    ...options,
  });
  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(error.detail || `API Error: ${res.status}`);
  }
  return res.json();
}

// ---- Files API ----
export const filesApi = {
  upload: async (files: File[], workspaceId = 'default') => {
    const formData = new FormData();
    files.forEach((f) => formData.append('files', f));
    const res = await fetch(`${API_BASE}/api/files/upload?workspace_id=${workspaceId}`, {
      method: 'POST', body: formData,
    });
    if (!res.ok) throw new Error('Upload failed');
    return res.json();
  },
  list: (workspaceId = 'default') =>
    request<any[]>(`/api/files?workspace_id=${workspaceId}`),
  get: (fileId: string) => request<any>(`/api/files/${fileId}`),
  delete: (fileId: string) =>
    request<any>(`/api/files/${fileId}`, { method: 'DELETE' }),
  process: (fileId: string) =>
    request<any>(`/api/files/${fileId}/process`, { method: 'POST' }),
};

// ---- COA API ----
export const coaApi = {
  getAccounts: (fileId: string, page = 1, pageSize = 100, search?: string) => {
    let url = `/api/coa/${fileId}/accounts?page=${page}&page_size=${pageSize}`;
    if (search) url += `&search=${encodeURIComponent(search)}`;
    return request<any>(url);
  },
  getTree: (fileId: string) => request<any>(`/api/coa/${fileId}/tree`),
  createAccount: (fileId: string, data: {
    account_code: string; description: string;
    account_type?: string; parent_code?: string; sort_order?: number;
  }) => request<any>(`/api/coa/${fileId}/accounts`, { method: 'POST', body: JSON.stringify(data) }),
  patchAccount: (fileId: string, accountCode: string, data: {
    description?: string; account_type?: string; parent_code?: string; sort_order?: number;
  }) => request<any>(`/api/coa/${fileId}/accounts/${encodeURIComponent(accountCode)}`, {
    method: 'PATCH', body: JSON.stringify(data),
  }),
  deleteAccount: (fileId: string, accountCode: string, children: 'reparent' | 'cascade' = 'reparent') =>
    request<any>(`/api/coa/${fileId}/accounts/${encodeURIComponent(accountCode)}?children=${children}`, {
      method: 'DELETE',
    }),
  getChildren: (fileId: string, accountCode: string) =>
    request<any>(`/api/coa/${fileId}/accounts/${encodeURIComponent(accountCode)}/children`),
  getAncestry: (fileId: string, accountCode: string) =>
    request<any>(`/api/coa/${fileId}/accounts/${encodeURIComponent(accountCode)}/ancestry`),
  reorder: (fileId: string, reorders: { account_code: string; sort_order: number }[]) =>
    request<any>(`/api/coa/${fileId}/accounts/reorder`, {
      method: 'PATCH', body: JSON.stringify({ reorders }),
    }),
  updateAccount: (accountId: string, data: { field_name: string; old_value?: string; new_value: string }) =>
    request<any>(`/api/coa/accounts/${accountId}`, {
      method: 'PUT', body: JSON.stringify(data),
    }),
  getVersions: (accountId: string) =>
    request<any[]>(`/api/coa/accounts/${accountId}/versions`),
  getAudit: (accountId: string) =>
    request<any[]>(`/api/coa/accounts/${accountId}/audit`),
  exportCOA: (fileId: string) => {
    window.open(`${API_BASE}/api/coa/${fileId}/export`, "_blank");
  },
  getStaleSummary: (fileId: string) =>
    request<{
      stale_count: number;
      affected_sessions: { session_id: string; session_name: string; stale_mapping_count: number }[];
      has_conflicts: boolean;
      remap_available: boolean;
    }>(`/api/coa/${fileId}/stale-summary`),
};

// ---- Mappings API ----
export const mappingsApi = {
  createSession: (data: { source_file_id: string; target_file_id: string; name: string; workspace_id?: string }) =>
    request<any>('/api/mappings/sessions', { method: 'POST', body: JSON.stringify(data) }),
  listSessions: (workspaceId = 'default') =>
    request<any[]>(`/api/mappings/sessions?workspace_id=${workspaceId}`),
  getSession: (sessionId: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}`),
  deleteSession: (sessionId: string) =>
    fetch(`${API_BASE}/api/mappings/sessions/${sessionId}`, { method: 'DELETE' }),
  renameSession: (sessionId: string, sessionLabel: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}/rename`, {
      method: 'PATCH', body: JSON.stringify({ session_label: sessionLabel }),
    }),
  runAIMapping: (sessionId: string, forceRemap = false, domain?: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}/run-ai`, {
      method: 'POST', body: JSON.stringify({ force_remap: forceRemap, domain: domain || null }),
    }),
  getResults: (sessionId: string, status?: string, page = 1) => {
    let url = `/api/mappings/sessions/${sessionId}/results?page=${page}`;
    if (status) url += `&status=${status}`;
    return request<any[]>(url);
  },
  manualMap: (mappingId: string, targetAccountId: string, comment?: string) =>
    request<any>(`/api/mappings/${mappingId}`, {
      method: 'PUT', body: JSON.stringify({ target_account_id: targetAccountId, comment }),
    }),
  reviewMapping: (mappingId: string, data: { decision: string; comment?: string; new_target_id?: string }) =>
    request<any>(`/api/mappings/${mappingId}/review`, { method: 'POST', body: JSON.stringify(data) }),
  getStats: (sessionId: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}/stats`),
  bulkAction: (sessionId: string, mappingIds: string[], action: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}/bulk-action`, {
      method: 'POST', body: JSON.stringify({ mapping_ids: mappingIds, action }),
    }),
  getReviewQueue: (workspaceId = 'default') =>
    request<any[]>(`/api/mappings/review-queue?workspace_id=${workspaceId}`),
  getJobStatus: (sessionId: string) =>
    request<any>(`/api/mappings/sessions/${sessionId}/job`),
  exportSession: (sessionId: string, format: "xlsx" | "csv" = "xlsx") => {
    window.open(`${API_BASE}/api/mappings/sessions/${sessionId}/export?format=${format}`, "_blank");
  },
  exportAll: (format: "xlsx" | "csv" = "xlsx", workspaceId = "default") => {
    window.open(`${API_BASE}/api/mappings/export-all?format=${format}&workspace_id=${workspaceId}`, "_blank");
  },
};

// ---- Impact Analysis API ----
export const impactApi = {
  analyze: (accountId: string, fieldName: string, proposedValue: string) =>
    request<any>(
      `/api/coa/impact-analysis?account_id=${encodeURIComponent(accountId)}&field_name=${encodeURIComponent(fieldName)}&proposed_value=${encodeURIComponent(proposedValue)}`
    , { method: 'POST' }),
};

// ---- AI API ----
export const aiApi = {
  generateEmbeddings: (fileId: string) =>
    request<any>(`/api/ai/embed/${fileId}`, { method: 'POST' }),
  semanticSearch: (query: string, fileId: string, topK = 5) =>
    request<any>(`/api/ai/search`, {
      method: 'POST', body: JSON.stringify({ query, file_id: fileId, top_k: topK }),
    }),
  mapSingle: (accountId: string, targetFileId: string) =>
    request<any>(`/api/ai/map-single/${accountId}?target_file_id=${targetFileId}`, { method: 'POST' }),
  getReasoning: (mappingId: string) =>
    request<any[]>(`/api/ai/reasoning/${mappingId}`),
};

// ---- Chunked Upload API ----
export const chunkedUploadApi = {
  init: (filename: string, totalSize: number, totalChunks: number, workspaceId = 'default') =>
    request<{ upload_id: string; chunk_size: number }>(
      `/api/files/chunked/init?filename=${encodeURIComponent(filename)}&total_size=${totalSize}&total_chunks=${totalChunks}&workspace_id=${workspaceId}`,
      { method: 'POST' }
    ),
  uploadChunk: async (uploadId: string, chunkIndex: number, chunk: Blob) => {
    const formData = new FormData();
    formData.append('chunk', chunk, `chunk_${chunkIndex}`);
    const res = await fetch(`${API_BASE}/api/files/chunked/${uploadId}/chunk/${chunkIndex}`, {
      method: 'POST', body: formData,
    });
    if (!res.ok) throw new Error('Chunk upload failed');
    return res.json();
  },
  status: (uploadId: string) =>
    request<any>(`/api/files/chunked/${uploadId}/status`),
};

// ---- Integrations API ----
export const integrationsApi = {
  createConnection: (data: { name: string; integration_type: string; config: Record<string, any>; workspace_id?: string }) =>
    request<any>('/api/integrations/connections', { method: 'POST', body: JSON.stringify(data) }),
  listConnections: (workspaceId = 'default') =>
    request<any[]>(`/api/integrations/connections?workspace_id=${workspaceId}`),
  testConnection: (integration_type: string, config: Record<string, any>) =>
    request<any>('/api/integrations/test', { method: 'POST', body: JSON.stringify({ integration_type, config }) }),
  discoverSchema: (connectionId: string) =>
    request<any>(`/api/integrations/connections/${connectionId}/schema`),
  ingest: (connectionId: string, tableOrPath: string, workspaceId = 'default') =>
    request<any>('/api/integrations/ingest', {
      method: 'POST',
      body: JSON.stringify({ connection_id: connectionId, table_or_path: tableOrPath, workspace_id: workspaceId }),
    }),
};

// ---- Export API ----
export const exportApi = {
  exportMappingSession: async (sessionId: string, format: 'xlsx' | 'csv' = 'xlsx') => {
    const res = await fetch(`${API_BASE}/api/mappings/sessions/${sessionId}/export?format=${format}`);
    if (!res.ok) throw new Error('Export failed');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `mapping_${sessionId.slice(0, 8)}.${format}`;
    a.click();
    URL.revokeObjectURL(url);
  },
};
