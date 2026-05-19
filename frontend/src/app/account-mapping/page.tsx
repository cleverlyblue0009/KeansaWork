"use client";

import React, { useEffect, useState, useMemo, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { useMappingStore } from "@/stores/mappingStore";
import { useCOAStore } from "@/stores/coaStore";
import { exportApi, mappingsApi } from "@/lib/api";
import { useNotificationStore } from "@/stores/notificationStore";
import type { UploadedFile, MappingResult } from "@/types";
import { cn, getConfidenceLevel, formatDate } from "@/lib/utils";

const DOMAIN_OPTIONS = [
  { value: "", label: "Auto-detect" },
  { value: "Finance", label: "Finance / Chart of Accounts" },
  { value: "SupplyChain", label: "Supply Chain / Procurement" },
  { value: "Pharma", label: "Pharmaceutical / Life Sciences" },
  { value: "HR", label: "Human Resources" },
  { value: "IT", label: "Information Technology" },
  { value: "Healthcare", label: "Healthcare / Clinical" },
  { value: "Generic", label: "Generic (no domain rules)" },
];

/** Infer a 2-3 word sub-category from account code range and description. */
function inferSubCategory(code?: string, description?: string, type?: string): string {
  if (!type) return "N/A";
  const d = (description || "").toLowerCase();
  const prefix = parseInt((code || "").match(/^\d+/)?.[0] ?? "0", 10);

  if (type === "BS") {
    if (prefix > 0 && prefix < 2000) {
      if (d.includes("cash") || d.includes("bank") || d.includes("petty cash")) return "Cash & Equiv.";
      if (d.includes("receivable") || d.includes("debtor")) return "Receivables";
      if (d.includes("inventory") || d.includes("stock")) return "Inventory";
      if (d.includes("intangible") || d.includes("goodwill") || d.includes("patent")) return "Intangibles";
      if (d.includes("property") || d.includes("ppe") || d.includes("plant") || d.includes("equipment")) return "PPE";
      return "Assets";
    }
    if (prefix >= 2000 && prefix < 3000) {
      if (
        d.includes("long term") || d.includes("long-term") || d.includes("provision") ||
        d.includes("pension") || d.includes("deferred") || d.includes("non-current")
      ) return "Non-Current Liab.";
      return "Current Liab.";
    }
    if (prefix >= 3000 && prefix < 4000) return "Equity";
    // Fallback for non-numeric codes
    if (d.includes("asset")) return "Assets";
    if (d.includes("equity") || d.includes("reserve")) return "Equity";
    if (d.includes("provision") || d.includes("pension") || d.includes("long term")) return "Non-Current Liab.";
    return "Liabilities";
  }

  if (type === "PL") {
    if (
      d.includes("revenue") || d.includes("income") || d.includes("sales") ||
      d.includes("turnover") || d.includes("service charge")
    ) return "Revenue";
    if (d.includes("cogs") || d.includes("cost of goods") || d.includes("cost of sales")) return "COGS";
    return "Expenses";
  }

  return type;
}

function AccountMappingInner() {
  const searchParams = useSearchParams();
  const { files, fetchFiles, deleteFile } = useCOAStore();
  const {
    sourceFile, targetFile, setSourceFile, setTargetFile,
    currentSession, sessions, mappingResults, stats,
    isLoading, isMapping, selectedMapping, showExplanation,
    createSession, fetchSessions, runAIMapping,
    reviewMapping, selectMapping, selectSession,
    setFilterStatus, filterStatus, setShowExplanation,
    mappingProgress, mappingMessage,
  } = useMappingStore();
  const addNotification = useNotificationStore((s) => s.addNotification);

  const [isExporting, setIsExporting] = useState(false);
  const [deletingFileId, setDeletingFileId] = useState<string | null>(null);
  // Tracks the last session_id we auto-selected from the URL param.
  // String (not boolean) so a second navigate() with a different session_id re-triggers selection.
  const lastAutoSelectedId = useRef<string | null>(null);

  const handleExport = async (format: "xlsx" | "csv") => {
    if (!currentSession) return;
    setIsExporting(true);
    try {
      mappingsApi.exportSession(currentSession.id, format);
    } catch (e) {
      console.error("Export failed:", e);
    } finally {
      setIsExporting(false);
    }
  };

  const handleExportAll = (format: "xlsx" | "csv") => {
    mappingsApi.exportAll(format);
  };

  useEffect(() => { fetchFiles(); fetchSessions(); }, [fetchFiles, fetchSessions]);

  // Auto-select session from ?session_id= (set by notification action buttons).
  // Compares against lastAutoSelectedId so switching from notification 1 → notification 2
  // immediately re-triggers selection for the new session even on the same page.
  useEffect(() => {
    const sessionId = searchParams.get("session_id");
    if (!sessionId || sessions.length === 0 || files.length === 0) return;
    if (sessionId === lastAutoSelectedId.current) return; // already on this session
    const found = sessions.find((s) => s.id === sessionId);
    if (!found) return;
    lastAutoSelectedId.current = sessionId;
    selectSession(found);
    const src = files.find((f) => f.id === found.source_file_id) ?? null;
    const tgt = files.find((f) => f.id === found.target_file_id) ?? null;
    if (src) setSourceFile(src);
    if (tgt) setTargetFile(tgt);
  }, [searchParams, sessions, files, selectSession, setSourceFile, setTargetFile]);

  const readyFiles = useMemo(() => files.filter((f) => f.status === "ready"), [files]);

  const handleDeleteFile = async (fileId: string, filename: string) => {
    if (!window.confirm(`Delete "${filename}"? This cannot be undone.`)) return;
    setDeletingFileId(fileId);
    try {
      await deleteFile(fileId);
      addNotification({
        type: "warning",
        title: "File deleted",
        message: `"${filename}" and all its accounts have been removed.`,
      });
    } finally {
      setDeletingFileId(null);
    }
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <span className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
              <LinkIcon className="w-5 h-5 text-primary" />
            </span>
            Account Matching
          </h1>
          <p className="text-sm text-text-secondary mt-1">Match accounts between source and target Chart of Accounts structures</p>
        </div>
        <div className="flex items-center gap-2">
          {/* Download all sessions — always visible */}
          <button
            onClick={() => handleExportAll("xlsx")}
            title="Download all mapping sessions as a single XLSX file (one sheet per session)"
            className="px-3 py-2 text-xs rounded-lg bg-primary/10 text-primary border border-primary/30 hover:bg-primary/20 transition-colors flex items-center gap-1.5"
          >
            ↓ Download All Data
          </button>
          {/* Per-session export — only when a session is active */}
          {currentSession && (
            <>
              <button
                onClick={() => handleExport("xlsx")}
                disabled={isExporting}
                className="px-3 py-2 text-xs rounded-lg bg-success/15 text-success border border-success/30 hover:bg-success/25 transition-colors disabled:opacity-50 flex items-center gap-1.5"
              >
                {isExporting ? "Exporting..." : "↓ Session XLSX"}
              </button>
              <button
                onClick={() => handleExport("csv")}
                disabled={isExporting}
                className="px-3 py-2 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors disabled:opacity-50"
              >
                ↓ CSV
              </button>
            </>
          )}
        </div>
      </div>

      {/* How It Works */}
      <div className="glass-card px-5 py-3 flex items-center justify-between">
        <div className="flex items-center gap-2 text-sm text-text-secondary">
          <InfoIcon className="w-4 h-4 text-primary" />
          Select two Chart of Accounts files to map: a <strong className="text-text-primary">Source</strong> (left) and a <strong className="text-text-primary">Target</strong> (right). All files uploaded in the Chart of Accounts page are shown below.
        </div>
      </div>

      {/* Source and Target File Selectors */}
      <div className="grid grid-cols-2 gap-6">
        <FileSelector
          title="Source Account File"
          titleColor="text-success"
          icon="S"
          iconBg="bg-success"
          files={readyFiles}
          selectedFile={sourceFile}
          onSelect={setSourceFile}
          excludeFileId={targetFile?.id}
          onDelete={handleDeleteFile}
          deletingFileId={deletingFileId}
        />
        <FileSelector
          title="Target Account File"
          titleColor="text-danger"
          icon="T"
          iconBg="bg-danger"
          files={readyFiles}
          selectedFile={targetFile}
          onSelect={setTargetFile}
          excludeFileId={sourceFile?.id}
          onDelete={handleDeleteFile}
          deletingFileId={deletingFileId}
        />
      </div>

      {/* Mapping Controls */}
      {sourceFile && targetFile && (
        <MappingControls
          sourceFile={sourceFile}
          targetFile={targetFile}
          currentSession={currentSession}
          isMapping={isMapping}
          onCreateSession={createSession}
          onRunMapping={runAIMapping}
        />
      )}

      {/* Live Progress Bar — shown while AI mapping runs in background */}
      {isMapping && (
        <div className="glass-card px-5 py-4 space-y-2 border border-primary/20">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-3 h-3 border-2 border-primary border-t-transparent rounded-full animate-spin" />
              <span className="text-sm font-medium text-primary">AI Mapping in progress…</span>
            </div>
            <span className="text-xs text-text-muted font-mono">{mappingProgress}%</span>
          </div>
          <div className="w-full h-2 bg-surface-secondary rounded-full overflow-hidden">
            <div
              className="h-full bg-primary rounded-full transition-all duration-500"
              style={{ width: `${mappingProgress}%` }}
            />
          </div>
          {mappingMessage && (
            <p className="text-xs text-text-muted">{mappingMessage}</p>
          )}
        </div>
      )}

      {/* Mapping Results */}
      {currentSession && (
        <>
          {/* Stats Bar */}
          {stats && <MappingStatsBar stats={stats} domain={currentSession.detected_domain} results={mappingResults} />}

          {/* Filter Tabs + Review Action */}
          <div className="flex items-center justify-between gap-3">
            <FilterTabs
              filterStatus={filterStatus}
              onFilter={setFilterStatus}
            />
            <SendReviewButton
              results={mappingResults}
              onReview={reviewMapping}
              onNotify={addNotification}
            />
          </div>

          {/* Results Table */}
          <MappingResultsTable
            results={mappingResults}
            isLoading={isLoading}
            selectedMapping={selectedMapping}
            onSelectMapping={selectMapping}
            onReview={reviewMapping}
          />

          {/* Explanation Drawer */}
          {showExplanation && selectedMapping && (
            <ExplanationDrawer
              mapping={selectedMapping}
              domain={currentSession.detected_domain}
              onClose={() => { setShowExplanation(false); selectMapping(null); }}
              onReview={reviewMapping}
            />
          )}
        </>
      )}
    </div>
  );
}

export default function AccountMappingPage() {
  return (
    <React.Suspense fallback={null}>
      <AccountMappingInner />
    </React.Suspense>
  );
}

/* ============================================================
   File Selector Component
   ============================================================ */
function FileSelector({
  title, titleColor, icon, iconBg, files, selectedFile, onSelect, excludeFileId,
  onDelete, deletingFileId,
}: {
  title: string; titleColor: string; icon: string; iconBg: string;
  files: UploadedFile[]; selectedFile: UploadedFile | null;
  onSelect: (f: UploadedFile | null) => void; excludeFileId?: string;
  onDelete: (fileId: string, filename: string) => void;
  deletingFileId: string | null;
}) {
  const filteredFiles = files.filter((f) => f.id !== excludeFileId);
  return (
    <div className="glass-card overflow-hidden">
      <div className="px-5 py-3 border-b border-border flex items-center gap-2">
        <span className={cn("w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold text-white", iconBg)}>{icon}</span>
        <h3 className={cn("text-sm font-semibold", titleColor)}>{title}</h3>
      </div>
      <div className="max-h-56 overflow-y-auto divide-y divide-border/30">
        {filteredFiles.length === 0 ? (
          <div className="p-8 text-center text-sm text-text-muted">No files available. Upload files in Chart of Accounts first.</div>
        ) : (
          filteredFiles.map((file) => (
            <div key={file.id} className={cn("flex items-center gap-3 px-5 py-3 group transition-colors",
              selectedFile?.id === file.id ? "bg-primary/8" : "hover:bg-surface-secondary/50")}>
              <label className="flex items-center gap-3 flex-1 min-w-0 cursor-pointer">
                <input type="radio" name={title} checked={selectedFile?.id === file.id}
                  onChange={() => onSelect(file)} className="w-3.5 h-3.5 accent-primary shrink-0" />
                <div className="flex-1 min-w-0">
                  <p className="text-sm font-medium text-text-primary truncate">{file.original_filename}</p>
                  <p className="text-[11px] text-text-muted">{file.file_type.toUpperCase()} · {formatDate(file.created_at)}</p>
                </div>
                <div className="flex items-center gap-2 shrink-0">
                  <span className={cn("px-1.5 py-0.5 rounded text-[9px] font-semibold",
                    file.source_type === "upload" ? "bg-blue-500/15 text-blue-400" : "bg-purple-500/15 text-purple-400")}>
                    {file.source_type === "upload" ? "Local" : "Client File"}
                  </span>
                  <span className="text-[11px] text-text-secondary">{file.row_count} accounts</span>
                </div>
              </label>
              {/* Delete button — visible on row hover */}
              <button
                onClick={(e) => { e.stopPropagation(); onDelete(file.id, file.original_filename); }}
                disabled={deletingFileId === file.id}
                title="Delete file"
                className="opacity-0 group-hover:opacity-100 shrink-0 w-6 h-6 rounded flex items-center justify-center text-text-muted hover:text-danger hover:bg-danger/10 transition-all disabled:opacity-50"
              >
                {deletingFileId === file.id
                  ? <div className="w-3 h-3 border border-danger border-t-transparent rounded-full animate-spin" />
                  : <TrashIcon className="w-3.5 h-3.5" />}
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}

/* ============================================================
   Mapping Controls — includes domain selector (D5)
   ============================================================ */
function MappingControls({
  sourceFile, targetFile, currentSession, isMapping, onCreateSession, onRunMapping,
}: {
  sourceFile: UploadedFile; targetFile: UploadedFile;
  currentSession: any; isMapping: boolean;
  onCreateSession: (name: string) => void;
  onRunMapping: (force?: boolean, domain?: string) => void;
}) {
  const [sessionName, setSessionName] = useState("");
  const [selectedDomain, setSelectedDomain] = useState("");

  return (
    <div className="glass-card px-5 py-4">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <h3 className="text-sm font-semibold text-text-primary flex items-center gap-2">
            <span className="text-lg">🔗</span> Mapping Details
          </h3>
          <p className="text-xs text-text-muted mt-1">
            {sourceFile.original_filename} → {targetFile.original_filename}
          </p>
        </div>

        <div className="flex items-center gap-3 flex-wrap">
          {/* Domain selector (D5) */}
          <div className="flex items-center gap-2">
            <label className="text-xs text-text-muted whitespace-nowrap">Domain:</label>
            <select
              value={selectedDomain}
              onChange={(e) => setSelectedDomain(e.target.value)}
              className="bg-surface-secondary border border-border rounded-lg px-2 py-1.5 text-xs text-text-primary focus:outline-none focus:border-primary"
            >
              {DOMAIN_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>{opt.label}</option>
              ))}
            </select>
          </div>

          {!currentSession ? (
            <>
              <input
                value={sessionName}
                onChange={(e) => setSessionName(e.target.value)}
                placeholder="Mapping session name..."
                className="bg-surface-secondary border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary w-52"
              />
              <button
                onClick={() => {
                  const name = sessionName || `${sourceFile.original_filename} → ${targetFile.original_filename}`;
                  onCreateSession(name);
                }}
                className="px-4 py-2 text-sm rounded-lg bg-primary text-white hover:bg-primary-hover transition-colors"
              >
                Create Session
              </button>
            </>
          ) : (
            <>
              <span className="text-xs text-text-muted">Session: {currentSession.name}</span>
              <button
                onClick={() => onRunMapping(false, selectedDomain || undefined)}
                disabled={isMapping}
                className="px-4 py-2 text-sm rounded-lg bg-primary text-white hover:bg-primary-hover transition-colors disabled:opacity-50 flex items-center gap-2"
              >
                {isMapping ? (
                  <><div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" /> Mapping...</>
                ) : <>🤖 Run AI Mapping</>}
              </button>
              <button
                onClick={() => onRunMapping(true, selectedDomain || undefined)}
                disabled={isMapping}
                className="px-3 py-2 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors disabled:opacity-50"
              >
                🔄 Re-map All
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/* ============================================================
   Mapping Stats Bar — shows domain + confidence dist (D8)
   ============================================================ */
function MappingStatsBar({ stats, domain, results }: { stats: any; domain?: string; results: MappingResult[] }) {
  const items = [
    { label: "Total", value: stats.total, color: "text-text-primary" },
    { label: "Auto Accepted", value: stats.auto_accepted, color: "text-success" },
    { label: "In Review", value: stats.in_review, color: "text-warning" },
    { label: "Approved", value: stats.approved, color: "text-success" },
    { label: "Unresolved", value: stats.unresolved, color: "text-danger" },
    { label: "Stale", value: stats.stale, color: "text-warning" },
    { label: "Avg Confidence", value: `${(stats.average_confidence * 100).toFixed(1)}%`, color: "text-primary" },
  ];

  // Build confidence distribution (10 buckets: 0-10%, 10-20%, ..., 90-100%)
  const buckets = Array.from({ length: 10 }, (_, i) => ({ label: `${i * 10}`, count: 0 }));
  results.forEach((r) => {
    const idx = Math.min(9, Math.floor(r.confidence * 10));
    buckets[idx].count++;
  });
  const maxCount = Math.max(...buckets.map((b) => b.count), 1);

  return (
    <div className="glass-card px-5 py-3 space-y-3">
      <div className="flex items-center gap-6 flex-wrap">
        {/* Domain badge */}
        {domain && (
          <div className="flex items-center gap-1.5 mr-4 border-r border-border pr-4">
            <span className="text-[10px] text-text-muted uppercase tracking-wider">Domain</span>
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary/15 text-primary">{domain}</span>
          </div>
        )}
        {items.map((item) => (
          <div key={item.label} className="text-center">
            <p className={cn("text-lg font-bold", item.color)}>{item.value}</p>
            <p className="text-[10px] text-text-muted uppercase tracking-wider">{item.label}</p>
          </div>
        ))}
      </div>

      {/* Confidence distribution histogram */}
      {results.length > 0 && (
        <div className="pt-2 border-t border-border/50">
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Confidence Distribution</p>
          <div className="flex items-end gap-1 h-10">
            {buckets.map((b, i) => {
              const pct = (b.count / maxCount) * 100;
              const color = i >= 9 ? "bg-success" : i >= 8 ? "bg-success/70" : i >= 7 ? "bg-warning" : "bg-danger/70";
              return (
                <div key={i} className="flex-1 flex flex-col items-center gap-0.5" title={`${b.label}-${+b.label + 10}%: ${b.count} accounts`}>
                  <div className={cn("w-full rounded-t transition-all", color)} style={{ height: `${pct}%`, minHeight: b.count > 0 ? "2px" : "0" }} />
                  <span className="text-[8px] text-text-muted">{b.label}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

/* ============================================================
   Filter Tabs
   ============================================================ */
function FilterTabs({ filterStatus, onFilter }: { filterStatus: string | null; onFilter: (s: string | null) => void }) {
  const tabs = [
    { key: null, label: "All" },
    { key: "auto_accepted", label: "Auto Accepted" },
    { key: "review", label: "In Review" },
    { key: "approved", label: "Approved" },
    { key: "unresolved", label: "Unresolved" },
  ];
  return (
    <div className="flex gap-1">
      {tabs.map((tab) => (
        <button key={tab.key || "all"} onClick={() => onFilter(tab.key)}
          className={cn("px-3 py-1.5 text-xs rounded-lg transition-colors",
            filterStatus === tab.key ? "bg-primary text-white" : "bg-surface-secondary text-text-muted hover:text-text-primary")}>
          {tab.label}
        </button>
      ))}
    </div>
  );
}

/* ============================================================
   Mapping Results Table — with Sub-Category column (D7)
   ============================================================ */
function MappingResultsTable({
  results, isLoading, selectedMapping, onSelectMapping, onReview,
}: {
  results: MappingResult[]; isLoading: boolean;
  selectedMapping: MappingResult | null;
  onSelectMapping: (m: MappingResult | null) => void;
  onReview: (id: string, decision: string, comment?: string) => void;
}) {
  if (isLoading) {
    return (
      <div className="glass-card p-6 space-y-3">
        {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-12 w-full" />)}
      </div>
    );
  }
  if (results.length === 0) {
    return (
      <div className="glass-card p-12 text-center">
        <div className="w-16 h-16 rounded-2xl bg-surface-secondary flex items-center justify-center mx-auto mb-4">
          <LinkIcon className="w-8 h-8 text-text-muted" />
        </div>
        <p className="text-sm text-text-muted">No mapping results yet</p>
        <p className="text-xs text-text-muted mt-1">Run AI Mapping to generate semantic matches</p>
      </div>
    );
  }
  return (
    <div className="glass-card overflow-hidden">
      <div className="overflow-auto max-h-[500px]">
        <table className="data-table">
          <thead>
            <tr>
              <th>Source Account</th>
              <th>Source Description</th>
              <th className="w-10 text-center">→</th>
              <th>Target Account</th>
              <th>Target Description</th>
              <th className="w-36">Sub-Category</th>
              <th className="w-28">Confidence</th>
              <th className="w-28">Status</th>
              <th className="w-32">Actions</th>
            </tr>
          </thead>
          <tbody>
            {results.map((m) => {
              const srcSub = inferSubCategory(m.source_account?.account_code, m.source_account?.description, m.source_account?.account_type);
              const tgtSub = inferSubCategory(m.target_account?.account_code, m.target_account?.description, m.target_account?.account_type);
              const subMismatch = srcSub !== "N/A" && tgtSub !== "N/A" && srcSub !== tgtSub;
              return (
                <tr key={m.id} onClick={() => onSelectMapping(m)}
                  className={cn("cursor-pointer", selectedMapping?.id === m.id && "!bg-primary/8", m.is_stale && "opacity-70")}>
                  <td className="font-mono text-primary text-xs">{m.source_account?.account_code || "—"}</td>
                  <td className="text-sm">{m.source_account?.description || "—"}</td>
                  <td className="text-center text-text-muted">→</td>
                  <td className="font-mono text-xs">{m.target_account?.account_code || "—"}</td>
                  <td className="text-sm">{m.target_account?.description || "—"}</td>
                  {/* Sub-category column — red when source/target sub-categories don't match */}
                  <td>
                    <div className={cn("text-[10px] font-medium", subMismatch ? "text-danger" : "text-text-secondary")}>
                      <span>{srcSub}</span>
                      {tgtSub !== "N/A" && srcSub !== tgtSub && (
                        <><br /><span className="opacity-70">→ {tgtSub}</span></>
                      )}
                      {subMismatch && <span className="ml-1 text-danger font-bold">⚠</span>}
                    </div>
                  </td>
                  <td><ConfidenceBadge confidence={m.confidence} /></td>
                  <td><StatusBadge status={m.status} isStale={m.is_stale} /></td>
                  <td>
                    <div className="flex items-center gap-1" onClick={(e) => e.stopPropagation()}>
                      {(m.status === "review" || m.status === "auto_accepted") && (
                        <>
                          <button onClick={() => onReview(m.id, "approved")}
                            className="px-2 py-1 text-[10px] rounded bg-success/15 text-success hover:bg-success/25 transition-colors">
                            ✓ Accept
                          </button>
                          <button onClick={() => onReview(m.id, "rejected")}
                            className="px-2 py-1 text-[10px] rounded bg-danger/15 text-danger hover:bg-danger/25 transition-colors">
                            ✕ Reject
                          </button>
                        </>
                      )}
                      <button onClick={() => onSelectMapping(m)}
                        className="px-2 py-1 text-[10px] rounded bg-primary/15 text-primary hover:bg-primary/25 transition-colors">
                        🔍 View
                      </button>
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/* ============================================================
   Confidence Badge
   ============================================================ */
function ConfidenceBadge({ confidence }: { confidence: number }) {
  const level = getConfidenceLevel(confidence);
  return (
    <span className={cn("px-2 py-0.5 rounded-full text-[11px] font-semibold", `confidence-${level}`)}>
      {(confidence * 100).toFixed(0)}%
    </span>
  );
}

/* ============================================================
   Status Badge
   ============================================================ */
function StatusBadge({ status, isStale }: { status: string; isStale: boolean }) {
  if (isStale) return <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-warning/15 text-warning">⚠ Stale</span>;
  const styles: Record<string, string> = {
    auto_accepted: "bg-success/15 text-success", approved: "bg-success/15 text-success",
    review: "bg-warning/15 text-warning", rejected: "bg-danger/15 text-danger",
    unresolved: "bg-danger/15 text-danger", pending: "bg-surface-secondary text-text-muted",
  };
  const labels: Record<string, string> = {
    auto_accepted: "✓ Auto", approved: "✓ Approved", review: "👁 Review",
    rejected: "✕ Rejected", unresolved: "? Unresolved", pending: "⏳ Pending",
  };
  return (
    <span className={cn("px-2 py-0.5 rounded text-[10px] font-semibold", styles[status] || styles.pending)}>
      {labels[status] || status}
    </span>
  );
}

/* ============================================================
   Explanation Drawer — D6: domain badge, sub-category signals, no empty reasoning
   ============================================================ */
function ExplanationDrawer({
  mapping, domain, onClose, onReview,
}: {
  mapping: MappingResult; domain?: string;
  onClose: () => void;
  onReview: (id: string, decision: string, comment?: string) => void;
}) {
  const srcSub = inferSubCategory(mapping.source_account?.account_code, mapping.source_account?.description, mapping.source_account?.account_type);
  const tgtSub = inferSubCategory(mapping.target_account?.account_code, mapping.target_account?.description, mapping.target_account?.account_type);
  const subMatch = srcSub === "N/A" || tgtSub === "N/A" || srcSub === tgtSub;

  return (
    <div className="fixed inset-y-0 right-0 w-[500px] bg-surface border-l border-border shadow-2xl z-50 flex flex-col animate-fade-in">
      {/* Header */}
      <div className="px-6 py-4 border-b border-border flex items-center justify-between">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold text-text-primary">🤖 AI Mapping Explanation</h3>
          {(domain || mapping.detected_domain) && (
            <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-primary/15 text-primary">
              {domain || mapping.detected_domain}
            </span>
          )}
        </div>
        <button onClick={onClose} className="text-text-muted hover:text-text-primary transition-colors">✕</button>
      </div>

      <div className="flex-1 overflow-y-auto p-6 space-y-5">
        {/* Source */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Source Account</p>
          <div className="glass-card p-4">
            <p className="font-mono text-primary text-sm">{mapping.source_account?.account_code}</p>
            <p className="text-sm text-text-primary mt-1">{mapping.source_account?.description}</p>
            <p className="text-xs text-text-muted mt-1">Type: {mapping.source_account?.account_type || "N/A"}</p>
          </div>
        </div>

        {/* Target */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Best Match (Target)</p>
          <div className="glass-card p-4 glow-primary">
            <p className="font-mono text-sm">{mapping.target_account?.account_code}</p>
            <p className="text-sm text-text-primary mt-1">{mapping.target_account?.description}</p>
            <p className="text-xs text-text-muted mt-1">Type: {mapping.target_account?.account_type || "N/A"}</p>
          </div>
        </div>

        {/* Confidence + Sub-category match (D6) */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Confidence & Classification</p>
          <div className="space-y-2">
            <div className="flex items-center gap-3">
              <ConfidenceBadge confidence={mapping.confidence} />
              <div className="flex-1 bg-surface-secondary rounded-full h-2">
                <div
                  className={cn("h-2 rounded-full transition-all",
                    mapping.confidence >= 0.9 ? "bg-success" : mapping.confidence >= 0.75 ? "bg-warning" : "bg-danger")}
                  style={{ width: `${mapping.confidence * 100}%` }}
                />
              </div>
            </div>
            {/* Sub-category match row */}
            <div className="flex items-center gap-2 text-xs">
              <span className="text-text-muted">Sub-category:</span>
              <span className="font-medium text-text-primary">{srcSub}</span>
              <span className="text-text-muted">→</span>
              <span className={cn("font-medium", subMatch ? "text-success" : "text-danger")}>{tgtSub}</span>
              {subMatch
                ? <span className="text-success text-[10px]">✓ Match</span>
                : <span className="text-danger text-[10px] font-semibold">⚠ Mismatch</span>}
            </div>
          </div>
        </div>

        {/* AI Reasoning — never shows "No reasoning available" (D6) */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">AI Reasoning</p>
          {mapping.ai_reasoning && mapping.ai_reasoning.trim() ? (
            <div className="glass-card p-4 text-sm text-text-secondary leading-relaxed">
              {mapping.ai_reasoning}
            </div>
          ) : (
            <div className="glass-card p-4 border border-warning/30 bg-warning/5">
              <p className="text-xs text-warning font-medium">⚠ Reasoning not captured for this mapping.</p>
              <p className="text-xs text-text-muted mt-1">Re-run the mapping session to generate AI explanations.</p>
            </div>
          )}
        </div>

        {/* Vocabulary normalisation chip — shown if present */}
        {mapping.vocabulary_normalised && (
          <div>
            <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Vocabulary Normalisation</p>
            <span className="inline-flex items-center gap-1 px-2 py-1 rounded-full text-xs bg-primary/10 text-primary border border-primary/20">
              {mapping.vocabulary_normalised}
            </span>
          </div>
        )}

        {/* Candidates */}
        {mapping.candidate_matches && mapping.candidate_matches.length > 0 && (
          <div>
            <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Top Candidates</p>
            <div className="space-y-2">
              {mapping.candidate_matches.map((c, i) => (
                <div key={i} className="glass-card p-3 flex items-center justify-between">
                  <div>
                    <p className="font-mono text-xs text-text-secondary">{c.account_code}</p>
                    <p className="text-sm text-text-primary">{c.description}</p>
                  </div>
                  <span className="text-xs text-text-muted">{(c.similarity_score * 100).toFixed(1)}%</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Footer Actions */}
      <div className="px-6 py-4 border-t border-border flex items-center gap-3">
        <button onClick={() => { onReview(mapping.id, "approved"); onClose(); }}
          className="flex-1 py-2 text-sm rounded-lg bg-success/20 text-success hover:bg-success/30 transition-colors">
          ✓ Approve
        </button>
        <button onClick={() => { onReview(mapping.id, "rejected"); onClose(); }}
          className="flex-1 py-2 text-sm rounded-lg bg-danger/20 text-danger hover:bg-danger/30 transition-colors">
          ✕ Reject
        </button>
      </div>
    </div>
  );
}

/* ============================================================
   Send for Review Button
   ============================================================ */
function SendReviewButton({
  results, onReview, onNotify,
}: {
  results: MappingResult[];
  onReview: (id: string, decision: string) => void;
  onNotify: (n: any) => void;
}) {
  const [sending, setSending] = useState(false);

  // auto_accepted accounts that haven't been manually touched are candidates for review
  const reviewable = results.filter((r) => r.status === "auto_accepted");
  if (reviewable.length === 0) return null;

  const handleSend = async () => {
    setSending(true);
    try {
      // Mark all auto-accepted as "review" status so a reviewer can confirm
      await Promise.all(reviewable.map((r) => onReview(r.id, "review")));
      onNotify({
        type: "review",
        title: `${reviewable.length} mapping${reviewable.length !== 1 ? "s" : ""} sent for review`,
        message: `${reviewable.length} auto-accepted mapping${reviewable.length !== 1 ? "s" : ""} have been queued for human review. Open the Account Matching page to approve or reject them.`,
        href: "/account-mapping",
      });
    } finally {
      setSending(false);
    }
  };

  return (
    <button
      onClick={handleSend}
      disabled={sending}
      className="px-3 py-1.5 text-xs rounded-lg bg-warning/15 text-warning border border-warning/30 hover:bg-warning/25 transition-colors disabled:opacity-50 flex items-center gap-1.5 shrink-0"
    >
      {sending ? (
        <div className="w-3 h-3 border border-warning border-t-transparent rounded-full animate-spin" />
      ) : (
        <span>👁</span>
      )}
      Send {reviewable.length} for Review
    </button>
  );
}

/* ============================================================
   Icons
   ============================================================ */
function LinkIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M15 7h3a5 5 0 0 1 0 10h-3m-6 0H6A5 5 0 0 1 6 7h3"/><line x1="8" y1="12" x2="16" y2="12"/></svg>;
}
function InfoIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/></svg>;
}
function TrashIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6l-1 14H6L5 6"/><path d="M10 11v6"/><path d="M14 11v6"/><path d="M9 6V4h6v2"/></svg>;
}
