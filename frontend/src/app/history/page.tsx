"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useCOAStore } from "@/stores/coaStore";
import { coaApi } from "@/lib/api";
import type { UploadedFile, Account, AccountVersion } from "@/types";
import { cn, formatDate } from "@/lib/utils";

export default function HistoryPage() {
  const { files, accounts, fetchFiles, fetchAccounts, isLoadingFiles } = useCOAStore();
  const [selectedFile, setSelectedFile] = useState<UploadedFile | null>(null);
  const [selectedAccount, setSelectedAccount] = useState<Account | null>(null);
  const [versions, setVersions] = useState<AccountVersion[]>([]);
  const [auditLogs, setAuditLogs] = useState<any[]>([]);
  const [activeTab, setActiveTab] = useState<"versions" | "audit">("versions");
  const [loading, setLoading] = useState(false);
  const [diffView, setDiffView] = useState<{ v1: AccountVersion; v2: AccountVersion } | null>(null);

  useEffect(() => { fetchFiles(); }, [fetchFiles]);

  const handleFileSelect = async (file: UploadedFile) => {
    setSelectedFile(file);
    setSelectedAccount(null);
    setVersions([]);
    setAuditLogs([]);
    await fetchAccounts(file.id, 1);
  };

  const handleAccountSelect = async (account: Account) => {
    setSelectedAccount(account);
    setLoading(true);
    try {
      const [v, a] = await Promise.all([
        coaApi.getVersions(account.id),
        coaApi.getAudit(account.id),
      ]);
      setVersions(v as AccountVersion[]);
      setAuditLogs(a as any[]);
    } catch (e) {
      console.error("Failed to load history:", e);
    } finally {
      setLoading(false);
    }
  };

  const readyFiles = files.filter((f) => f.status === "ready");

  return (
    <div className="space-y-6 animate-fade-in">
      <div>
        <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
          <span className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
            <HistoryIcon className="w-5 h-5 text-primary" />
          </span>
          Version History & Audit Trail
        </h1>
        <p className="text-sm text-text-secondary mt-1">Track every change made to your chart of accounts</p>
      </div>

      <div className="grid grid-cols-12 gap-6">
        {/* Left: File + Account selectors */}
        <div className="col-span-3 space-y-4">
          {/* File selector */}
          <div className="glass-card overflow-hidden">
            <div className="px-4 py-3 border-b border-border">
              <p className="text-xs font-semibold uppercase tracking-wider text-text-muted">Files</p>
            </div>
            <div className="divide-y divide-border/30 max-h-48 overflow-y-auto">
              {readyFiles.map((f) => (
                <button
                  key={f.id}
                  onClick={() => handleFileSelect(f)}
                  className={cn(
                    "w-full text-left px-4 py-3 transition-colors text-sm",
                    selectedFile?.id === f.id ? "bg-primary/10 text-primary" : "text-text-secondary hover:bg-surface-secondary/50"
                  )}
                >
                  <p className="font-medium truncate">{f.original_filename}</p>
                  <p className="text-[11px] text-text-muted mt-0.5">{f.row_count} accounts</p>
                </button>
              ))}
              {readyFiles.length === 0 && (
                <p className="p-4 text-xs text-text-muted">No files available</p>
              )}
            </div>
          </div>

          {/* Account selector */}
          {selectedFile && (
            <div className="glass-card overflow-hidden">
              <div className="px-4 py-3 border-b border-border">
                <p className="text-xs font-semibold uppercase tracking-wider text-text-muted">Accounts</p>
              </div>
              <div className="divide-y divide-border/30 max-h-96 overflow-y-auto">
                {accounts.map((a) => (
                  <button
                    key={a.id}
                    onClick={() => handleAccountSelect(a)}
                    className={cn(
                      "w-full text-left px-4 py-2.5 transition-colors",
                      selectedAccount?.id === a.id ? "bg-primary/10" : "hover:bg-surface-secondary/50"
                    )}
                  >
                    <p className="font-mono text-xs text-primary">{a.account_code}</p>
                    <p className="text-[11px] text-text-secondary truncate mt-0.5">{a.description}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right: History content */}
        <div className="col-span-9">
          {!selectedAccount ? (
            <div className="glass-card p-16 text-center">
              <HistoryIcon className="w-12 h-12 text-text-muted mx-auto mb-4" />
              <p className="text-sm text-text-muted">Select a file and account to view its change history</p>
            </div>
          ) : loading ? (
            <div className="glass-card p-8 space-y-3">
              {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-16 w-full" />)}
            </div>
          ) : (
            <div className="space-y-4">
              {/* Account header */}
              <div className="glass-card px-5 py-4 flex items-center justify-between">
                <div>
                  <p className="font-mono text-primary text-sm">{selectedAccount.account_code}</p>
                  <p className="text-text-primary font-medium mt-0.5">{selectedAccount.description}</p>
                  <p className="text-xs text-text-muted mt-1">
                    Type: {selectedAccount.account_type || "N/A"} · Last modified: {formatDate(selectedAccount.updated_at)}
                  </p>
                </div>
                <span className={cn("px-2.5 py-1 rounded-full text-xs font-semibold",
                  selectedAccount.sync_status === "synced" ? "bg-success/15 text-success" :
                  selectedAccount.sync_status === "stale" ? "bg-warning/15 text-warning" : "bg-danger/15 text-danger"
                )}>
                  {selectedAccount.sync_status}
                </span>
              </div>

              {/* Tabs */}
              <div className="flex gap-1">
                {[
                  { key: "versions" as const, label: `Versions (${versions.length})` },
                  { key: "audit" as const, label: `Audit Trail (${auditLogs.length})` },
                ].map((tab) => (
                  <button
                    key={tab.key}
                    onClick={() => setActiveTab(tab.key)}
                    className={cn(
                      "px-4 py-2 text-sm rounded-lg transition-colors",
                      activeTab === tab.key ? "bg-primary text-white" : "bg-surface-secondary text-text-muted hover:text-text-primary"
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
              </div>

              {/* Version timeline */}
              {activeTab === "versions" && (
                <div className="glass-card overflow-hidden">
                  {versions.length === 0 ? (
                    <div className="p-8 text-center text-sm text-text-muted">No version history yet</div>
                  ) : (
                    <div className="divide-y divide-border/30">
                      {versions.map((v, idx) => (
                        <div key={v.id} className="px-5 py-4">
                          <div className="flex items-start justify-between">
                            <div className="flex items-start gap-3">
                              {/* Timeline dot */}
                              <div className="flex flex-col items-center mt-1">
                                <div className={cn("w-3 h-3 rounded-full border-2",
                                  idx === 0 ? "bg-primary border-primary" : "bg-surface-secondary border-border"
                                )} />
                                {idx < versions.length - 1 && <div className="w-0.5 h-10 bg-border mt-1" />}
                              </div>
                              <div>
                                <div className="flex items-center gap-2">
                                  <span className="text-xs font-semibold text-text-primary">v{v.version_number}</span>
                                  {idx === 0 && (
                                    <span className="px-1.5 py-0.5 rounded text-[9px] bg-primary/20 text-primary font-semibold">CURRENT</span>
                                  )}
                                </div>
                                <p className="text-xs text-text-muted mt-0.5">{formatDate(v.created_at)}</p>
                                {/* Diff */}
                                {v.changes_json && (
                                  <div className="mt-2 space-y-1">
                                    <p className="text-xs text-text-secondary">
                                      Changed: <span className="font-mono text-warning">{v.changes_json.field}</span>
                                    </p>
                                    <div className="flex gap-2 text-xs">
                                      <span className="px-2 py-0.5 rounded bg-danger/10 text-danger line-through">
                                        {v.changes_json.old || "(empty)"}
                                      </span>
                                      <span className="text-text-muted">→</span>
                                      <span className="px-2 py-0.5 rounded bg-success/10 text-success">
                                        {v.changes_json.new}
                                      </span>
                                    </div>
                                  </div>
                                )}
                              </div>
                            </div>
                            {idx > 0 && versions[0] && (
                              <button
                                onClick={() => setDiffView({ v1: versions[0], v2: v })}
                                className="text-[11px] text-primary hover:underline"
                              >
                                Compare with current
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Audit trail */}
              {activeTab === "audit" && (
                <div className="glass-card overflow-hidden">
                  {auditLogs.length === 0 ? (
                    <div className="p-8 text-center text-sm text-text-muted">No audit events yet</div>
                  ) : (
                    <div className="divide-y divide-border/30">
                      {auditLogs.map((log: any) => (
                        <div key={log.id} className="px-5 py-3 flex items-start gap-4">
                          <div className={cn("mt-0.5 px-2 py-0.5 rounded text-[10px] font-semibold shrink-0",
                            log.action === "update" ? "bg-warning/15 text-warning" :
                            log.action === "create" ? "bg-success/15 text-success" :
                            log.action === "delete" ? "bg-danger/15 text-danger" :
                            "bg-surface-secondary text-text-muted"
                          )}>
                            {log.action?.toUpperCase()}
                          </div>
                          <div className="flex-1 min-w-0">
                            {log.changes && (
                              <p className="text-sm text-text-secondary">
                                Field <span className="font-mono text-warning">{log.changes.field}</span> changed
                                {log.changes.old && (
                                  <> from <span className="line-through text-danger">{log.changes.old}</span></>
                                )}
                                {" "}to <span className="text-success">{log.changes.new}</span>
                              </p>
                            )}
                            <p className="text-xs text-text-muted mt-0.5">
                              {formatDate(log.timestamp)}
                              {log.user_id && <> · User: {log.user_id}</>}
                            </p>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Diff modal */}
              {diffView && (
                <DiffModal
                  v1={diffView.v1}
                  v2={diffView.v2}
                  onClose={() => setDiffView(null)}
                />
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

/* ── Diff Modal ── */
function DiffModal({ v1, v2, onClose }: { v1: AccountVersion; v2: AccountVersion; onClose: () => void }) {
  return (
    <div className="fixed inset-0 bg-black/50 z-50 flex items-center justify-center" onClick={onClose}>
      <div className="glass-card w-[560px] max-h-[80vh] overflow-y-auto" onClick={(e) => e.stopPropagation()}>
        <div className="px-6 py-4 border-b border-border flex items-center justify-between">
          <h3 className="text-sm font-semibold text-text-primary">
            Comparing v{v2.version_number} → v{v1.version_number} (current)
          </h3>
          <button onClick={onClose} className="text-text-muted hover:text-text-primary">✕</button>
        </div>
        <div className="p-6 space-y-6">
          {[v2, v1].map((v, idx) => (
            <div key={v.id}>
              <p className="text-xs text-text-muted uppercase tracking-wider mb-3">
                {idx === 0 ? `v${v.version_number} (older)` : `v${v.version_number} (current)`}
              </p>
              {v.snapshot_json ? (
                <div className="glass-card p-4 space-y-2">
                  {Object.entries(v.snapshot_json).map(([k, val]) => (
                    <div key={k} className="flex gap-3 text-sm">
                      <span className="text-text-muted w-32 shrink-0">{k}:</span>
                      <span className={cn(
                        idx === 1 && v2.snapshot_json && String(v2.snapshot_json[k]) !== String(val)
                          ? "text-success font-medium" : "text-text-secondary"
                      )}>{String(val) || "(empty)"}</span>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="glass-card p-4 text-sm text-text-muted">Snapshot not available</div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ── Icons ── */
function HistoryIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M3 3v5h5"/><path d="M3.05 13A9 9 0 1 0 6 5.3L3 8"/><path d="M12 7v5l4 2"/></svg>;
}
