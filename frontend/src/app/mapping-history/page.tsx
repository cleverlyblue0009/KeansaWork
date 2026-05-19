"use client";

import React, { useEffect, useState, useCallback, useRef } from "react";
import { useSearchParams } from "next/navigation";
import { mappingsApi, exportApi } from "@/lib/api";
import type { MappingSession, MappingResult } from "@/types";
import { cn, formatDate } from "@/lib/utils";

/* ── Domain colour utility ── */
function domainColor(domain?: string): string {
  if (!domain) return "hsl(220, 65%, 45%)";
  let hash = 0;
  for (let i = 0; i < domain.length; i++) hash = (hash * 31 + domain.charCodeAt(i)) >>> 0;
  return `hsl(${hash % 360}, 65%, 45%)`;
}
function domainBg(domain?: string): string {
  if (!domain) return "rgba(99,102,241,0.15)";
  let hash = 0;
  for (let i = 0; i < domain.length; i++) hash = (hash * 31 + domain.charCodeAt(i)) >>> 0;
  return `hsla(${hash % 360}, 65%, 45%, 0.15)`;
}

export default function MappingHistoryPage() {
  return (
    <React.Suspense fallback={null}>
      <MappingHistoryInner />
    </React.Suspense>
  );
}

function MappingHistoryInner() {
  const searchParams = useSearchParams();
  const highlightAccountId = searchParams.get("account_id") ?? undefined;

  const [sessions, setSessions] = useState<MappingSession[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const [deleting, setDeleting] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const autoExpandedRef = useRef(false);

  const load = useCallback(async () => {
    setIsLoading(true);
    try {
      const data = await mappingsApi.listSessions();
      setSessions(data);
    } catch (e) {
      console.error("Failed to load sessions:", e);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  // Auto-expand first session when navigating from a "N mappings" link
  useEffect(() => {
    if (highlightAccountId && !autoExpandedRef.current && sessions.length > 0) {
      autoExpandedRef.current = true;
      setExpandedId(sessions[0].id);
    }
  }, [highlightAccountId, sessions]);

  const handleDelete = async (id: string) => {
    setDeleting(id);
    try {
      await mappingsApi.deleteSession(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      if (expandedId === id) setExpandedId(null);
    } finally {
      setDeleting(null);
    }
  };

  const handleRename = async (id: string, label: string) => {
    if (!label.trim()) return;
    try {
      const updated = await mappingsApi.renameSession(id, label.trim());
      setSessions((prev) => prev.map((s) => (s.id === id ? updated : s)));
    } finally {
      setRenaming(null);
    }
  };

  const handleExport = async (sessionId: string, format: "xlsx" | "csv") => {
    try { await exportApi.exportMappingSession(sessionId, format); } catch (e) { console.error(e); }
  };

  const filtered = sessions.filter((s) => {
    const q = search.toLowerCase();
    return (s.session_label || s.name).toLowerCase().includes(q) ||
      (s.detected_domain || "").toLowerCase().includes(q);
  });

  const completedSessions = filtered.filter((s) => s.status !== "draft");
  const draftSessions = filtered.filter((s) => s.status === "draft");

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <span className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
              <ClockIcon className="w-5 h-5 text-primary" />
            </span>
            Mapping History
          </h1>
          <p className="text-sm text-text-secondary mt-1">
            All mapping sessions — click a card to expand and view results
          </p>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <SearchIcon className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-text-muted" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search sessions..."
              className="bg-surface-secondary border border-border rounded-lg pl-8 pr-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary w-52"
            />
          </div>
          <button
            onClick={load}
            className="p-2 rounded-lg bg-surface-secondary border border-border text-text-muted hover:text-text-primary transition-colors"
          >
            <RefreshIcon className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Highlight notice */}
      {highlightAccountId && (
        <div className="glass-card px-5 py-3 flex items-center gap-3 border border-primary/30 bg-primary/5">
          <span className="text-primary text-sm">🔍</span>
          <p className="text-sm text-text-secondary">
            Showing mappings involving a specific account — highlighted rows below.
          </p>
        </div>
      )}

      {/* Summary bar */}
      <div className="glass-card px-5 py-3 flex items-center gap-6">
        <SummaryItem label="Total Sessions" value={sessions.length} />
        <SummaryItem label="Completed" value={completedSessions.length} color="text-success" />
        <SummaryItem label="Drafts" value={draftSessions.length} color="text-text-muted" />
        <SummaryItem
          label="Avg Accuracy"
          color="text-primary"
          value={
            completedSessions.length
              ? `${Math.round(completedSessions.reduce((s, x) =>
                  s + (x.total_accounts > 0 ? x.auto_mapped_count / x.total_accounts : 0), 0
                ) / completedSessions.length * 100)}%`
              : "—"
          }
        />
      </div>

      {isLoading ? (
        <div className="space-y-4">
          {[1, 2, 3].map((i) => (
            <div key={i} className="glass-card p-5 space-y-3">
              <div className="skeleton h-5 w-48" />
              <div className="skeleton h-4 w-full" />
            </div>
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <div className="glass-card p-16 text-center">
          <ClockIcon className="w-12 h-12 text-text-muted mx-auto mb-4" />
          <p className="text-sm text-text-muted">
            {search ? "No sessions match your search" : "No mapping sessions yet"}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {completedSessions.length > 0 && (
            <SessionGroup
              title="Completed"
              sessions={completedSessions}
              expandedId={expandedId}
              renaming={renaming}
              deleting={deleting}
              highlightAccountId={highlightAccountId}
              onExpand={(id) => setExpandedId(expandedId === id ? null : id)}
              onRename={(id) => setRenaming({ id, value: sessions.find((s) => s.id === id)?.session_label || sessions.find((s) => s.id === id)?.name || "" })}
              onRenameConfirm={handleRename}
              onRenameCancel={() => setRenaming(null)}
              onRenameChange={(v) => setRenaming((r) => r ? { ...r, value: v } : null)}
              onDelete={handleDelete}
              onExport={handleExport}
            />
          )}
          {draftSessions.length > 0 && (
            <SessionGroup
              title="Drafts"
              sessions={draftSessions}
              expandedId={expandedId}
              renaming={renaming}
              deleting={deleting}
              highlightAccountId={highlightAccountId}
              onExpand={(id) => setExpandedId(expandedId === id ? null : id)}
              onRename={(id) => setRenaming({ id, value: sessions.find((s) => s.id === id)?.session_label || sessions.find((s) => s.id === id)?.name || "" })}
              onRenameConfirm={handleRename}
              onRenameCancel={() => setRenaming(null)}
              onRenameChange={(v) => setRenaming((r) => r ? { ...r, value: v } : null)}
              onDelete={handleDelete}
              onExport={handleExport}
            />
          )}
        </div>
      )}
    </div>
  );
}

/* ── Summary item ── */
function SummaryItem({ label, value, color = "text-text-primary" }: { label: string; value: string | number; color?: string }) {
  return (
    <div className="text-center">
      <p className={cn("text-xl font-bold", color)}>{value}</p>
      <p className="text-[10px] text-text-muted uppercase tracking-wider">{label}</p>
    </div>
  );
}

/* ── Session group ── */
function SessionGroup({
  title, sessions, expandedId, renaming, deleting, highlightAccountId,
  onExpand, onRename, onRenameConfirm, onRenameCancel, onRenameChange, onDelete, onExport,
}: {
  title: string; sessions: MappingSession[]; expandedId: string | null;
  renaming: { id: string; value: string } | null; deleting: string | null;
  highlightAccountId?: string;
  onExpand: (id: string) => void;
  onRename: (id: string) => void;
  onRenameConfirm: (id: string, label: string) => void;
  onRenameCancel: () => void;
  onRenameChange: (v: string) => void;
  onDelete: (id: string) => void;
  onExport: (id: string, format: "xlsx" | "csv") => void;
}) {
  return (
    <div>
      <p className="text-[11px] font-semibold uppercase tracking-wider text-text-muted mb-2 px-1">
        {title} ({sessions.length})
      </p>
      <div className="space-y-3">
        {sessions.map((session) => (
          <SessionCard
            key={session.id}
            session={session}
            isExpanded={expandedId === session.id}
            isRenaming={renaming?.id === session.id}
            renameValue={renaming?.id === session.id ? renaming.value : ""}
            isDeleting={deleting === session.id}
            highlightAccountId={highlightAccountId}
            onExpand={() => onExpand(session.id)}
            onRename={() => onRename(session.id)}
            onRenameConfirm={(v) => onRenameConfirm(session.id, v)}
            onRenameCancel={onRenameCancel}
            onRenameChange={onRenameChange}
            onDelete={() => onDelete(session.id)}
            onExport={(fmt) => onExport(session.id, fmt)}
          />
        ))}
      </div>
    </div>
  );
}

/* ── Session Card ── */
function SessionCard({
  session, isExpanded, isRenaming, renameValue, isDeleting, highlightAccountId,
  onExpand, onRename, onRenameConfirm, onRenameCancel, onRenameChange, onDelete, onExport,
}: {
  session: MappingSession; isExpanded: boolean; isRenaming: boolean;
  renameValue: string; isDeleting: boolean; highlightAccountId?: string;
  onExpand: () => void; onRename: () => void;
  onRenameConfirm: (v: string) => void; onRenameCancel: () => void;
  onRenameChange: (v: string) => void; onDelete: () => void;
  onExport: (format: "xlsx" | "csv") => void;
}) {
  const displayName = session.session_label || session.name;
  const color = domainColor(session.detected_domain);
  const bg = domainBg(session.detected_domain);
  const autoRate = session.total_accounts > 0
    ? Math.round((session.auto_mapped_count / session.total_accounts) * 100) : 0;

  return (
    <div className={cn("glass-card overflow-hidden transition-all", isExpanded && "border-primary/30")}>
      {/* Card header — clickable to expand */}
      <div
        className="px-5 py-4 cursor-pointer hover:bg-surface-secondary/20 transition-colors"
        onClick={onExpand}
      >
        <div className="flex items-start justify-between gap-4">
          {/* Left */}
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              {/* Expand chevron */}
              <ChevronIcon className={cn("w-4 h-4 text-text-muted shrink-0 transition-transform", isExpanded && "rotate-90")} />

              {isRenaming ? (
                <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                  <input
                    autoFocus
                    value={renameValue}
                    onChange={(e) => onRenameChange(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") onRenameConfirm(renameValue);
                      if (e.key === "Escape") onRenameCancel();
                    }}
                    className="bg-surface-secondary border border-primary rounded-md px-2 py-1 text-sm text-text-primary focus:outline-none w-64"
                  />
                  <button onClick={() => onRenameConfirm(renameValue)} className="px-2 py-1 text-[11px] rounded bg-success/20 text-success hover:bg-success/30">Save</button>
                  <button onClick={onRenameCancel} className="px-2 py-1 text-[11px] rounded bg-surface-secondary text-text-muted hover:text-text-primary">Cancel</button>
                </div>
              ) : (
                <h3 className="text-sm font-semibold text-text-primary truncate max-w-sm">{displayName}</h3>
              )}

              {session.detected_domain && (
                <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold shrink-0" style={{ color, backgroundColor: bg }}>
                  {session.detected_domain}
                </span>
              )}
              <StatusChip status={session.status} />
            </div>

            <p className="text-xs text-text-muted mt-1 ml-6">
              Session ID: <span className="font-mono">{session.id.slice(0, 8)}</span>
              {session.completed_at
                ? <> · Completed {formatDate(session.completed_at)}</>
                : <> · Created {formatDate(session.created_at)}</>}
            </p>

            {session.status !== "draft" && (
              <div className="flex items-center gap-4 mt-2 ml-6 flex-wrap">
                <StatPill label="Total" value={session.total_accounts} />
                <StatPill label="Auto" value={session.auto_mapped_count} color="text-success" />
                <StatPill label="Review" value={session.review_count} color="text-warning" />
                <StatPill label="Unresolved" value={session.unresolved_count} color="text-danger" />
                {session.total_accounts > 0 && (
                  <span className="text-[10px] text-text-muted">{autoRate}% auto-accepted</span>
                )}
              </div>
            )}
          </div>

          {/* Right: actions */}
          <div className="flex items-center gap-1.5 shrink-0" onClick={(e) => e.stopPropagation()}>
            {session.status !== "draft" && (
              <>
                <button onClick={() => onExport("xlsx")} className="px-2 py-1 text-[10px] rounded bg-success/15 text-success hover:bg-success/25 transition-colors flex items-center gap-1">
                  <DownloadIcon className="w-3 h-3" /> XLSX
                </button>
                <button onClick={() => onExport("csv")} className="px-2 py-1 text-[10px] rounded bg-surface-secondary border border-border text-text-muted hover:text-text-primary transition-colors">
                  CSV
                </button>
              </>
            )}
            <button onClick={onRename} className="p-1.5 rounded text-text-muted hover:text-primary hover:bg-primary/10 transition-colors" title="Rename">
              <EditIcon className="w-3.5 h-3.5" />
            </button>
            <button onClick={onDelete} disabled={isDeleting} className="p-1.5 rounded text-text-muted hover:text-danger hover:bg-danger/10 transition-colors disabled:opacity-40">
              {isDeleting
                ? <div className="w-3.5 h-3.5 border-2 border-danger border-t-transparent rounded-full animate-spin" />
                : <TrashIcon className="w-3.5 h-3.5" />}
            </button>
          </div>
        </div>
      </div>

      {/* Expanded: mapping results */}
      {isExpanded && <MappingResultsPanel sessionId={session.id} highlightAccountId={highlightAccountId} />}
    </div>
  );
}

/* ── Expanded Mapping Results Panel ── */
function MappingResultsPanel({ sessionId, highlightAccountId }: { sessionId: string; highlightAccountId?: string }) {
  const [results, setResults] = useState<MappingResult[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [filterStatus, setFilterStatus] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const PAGE_SIZE = 50;

  const load = useCallback(async (status: string | null, p: number) => {
    setIsLoading(true);
    try {
      const data = await mappingsApi.getResults(sessionId, status || undefined, p);
      setResults(data);
    } catch (e) {
      console.error("Failed to load results:", e);
    } finally {
      setIsLoading(false);
    }
  }, [sessionId]);

  useEffect(() => { load(filterStatus, page); }, [load, filterStatus, page]);

  const FILTERS = [
    { key: null, label: "All" },
    { key: "auto_accepted", label: "Auto Accepted" },
    { key: "review", label: "In Review" },
    { key: "approved", label: "Approved" },
    { key: "unresolved", label: "Unresolved" },
    { key: "rejected", label: "Rejected" },
  ];

  return (
    <div className="border-t border-border bg-surface-secondary/20">
      {/* Filter bar */}
      <div className="px-5 py-2 flex items-center gap-2 border-b border-border/50 flex-wrap">
        <span className="text-[10px] text-text-muted uppercase tracking-wider mr-2">Filter:</span>
        {FILTERS.map((f) => (
          <button
            key={f.key ?? "all"}
            onClick={() => { setFilterStatus(f.key); setPage(1); }}
            className={cn(
              "px-2.5 py-1 text-[11px] rounded-md transition-colors",
              filterStatus === f.key
                ? "bg-primary text-white"
                : "bg-surface-secondary text-text-muted hover:text-text-primary",
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="p-6 space-y-2">
          {Array.from({ length: 5 }).map((_, i) => <div key={i} className="skeleton h-10 w-full" />)}
        </div>
      ) : results.length === 0 ? (
        <div className="p-8 text-center text-sm text-text-muted">No results for this filter</div>
      ) : (
        <>
          <div className="overflow-x-auto max-h-[380px] overflow-y-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="w-28">Source Code</th>
                  <th>Source Description</th>
                  <th className="w-8 text-center text-text-muted">→</th>
                  <th className="w-28">Target Code</th>
                  <th>Target Description</th>
                  <th className="w-24">Confidence</th>
                  <th className="w-28">Status</th>
                  <th className="w-16">By</th>
                </tr>
              </thead>
              <tbody>
                {results.map((m) => (
                  <MappingRow key={m.id} mapping={m} highlightAccountId={highlightAccountId} />
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="px-5 py-2 border-t border-border/50 flex items-center justify-between">
            <span className="text-[11px] text-text-muted">
              Showing {results.length} results (page {page})
            </span>
            <div className="flex items-center gap-1">
              <button
                disabled={page === 1}
                onClick={() => setPage((p) => p - 1)}
                className="px-2 py-1 text-[11px] rounded bg-surface-secondary text-text-muted hover:text-text-primary disabled:opacity-30 transition-colors"
              >
                ← Prev
              </button>
              <button
                disabled={results.length < PAGE_SIZE}
                onClick={() => setPage((p) => p + 1)}
                className="px-2 py-1 text-[11px] rounded bg-surface-secondary text-text-muted hover:text-text-primary disabled:opacity-30 transition-colors"
              >
                Next →
              </button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

/* ── Single mapping row ── */
function MappingRow({ mapping, highlightAccountId }: { mapping: MappingResult; highlightAccountId?: string }) {
  const [showReasoning, setShowReasoning] = useState(false);
  const isHighlighted = highlightAccountId && (
    mapping.source_account_id === highlightAccountId ||
    mapping.target_account_id === highlightAccountId
  );

  const statusStyles: Record<string, string> = {
    auto_accepted: "bg-success/15 text-success",
    approved: "bg-success/15 text-success",
    review: "bg-warning/15 text-warning",
    rejected: "bg-danger/15 text-danger",
    unresolved: "bg-danger/15 text-danger",
    pending: "bg-surface-secondary text-text-muted",
  };
  const statusLabels: Record<string, string> = {
    auto_accepted: "✓ Auto", approved: "✓ Approved",
    review: "👁 Review", rejected: "✕ Rejected",
    unresolved: "? Unresolved", pending: "⏳ Pending",
  };

  const conf = mapping.confidence;
  const confColor = conf >= 0.9 ? "text-success" : conf >= 0.75 ? "text-warning" : "text-danger";

  return (
    <>
      <tr
        className={cn(
          "cursor-pointer hover:bg-surface-secondary/40",
          mapping.is_stale && "opacity-60",
          isHighlighted && "bg-primary/10 ring-1 ring-inset ring-primary/30",
        )}
        onClick={() => setShowReasoning((v) => !v)}
        title="Click to toggle AI reasoning"
      >
        <td className="font-mono text-primary text-xs">{mapping.source_account?.account_code || "—"}</td>
        <td className="text-sm max-w-[220px] truncate" title={mapping.source_account?.description}>
          {mapping.source_account?.description || "—"}
        </td>
        <td className="text-center text-text-muted text-xs">→</td>
        <td className="font-mono text-xs">{mapping.target_account?.account_code || "—"}</td>
        <td className="text-sm max-w-[220px] truncate" title={mapping.target_account?.description}>
          {mapping.target_account?.description || "—"}
        </td>
        <td>
          <span className={cn("font-semibold text-xs", confColor)}>
            {(conf * 100).toFixed(0)}%
          </span>
        </td>
        <td>
          <span className={cn("px-1.5 py-0.5 rounded text-[10px] font-semibold", statusStyles[mapping.status] || statusStyles.pending)}>
            {statusLabels[mapping.status] || mapping.status}
          </span>
          {mapping.is_stale && <span className="ml-1 text-[9px] text-warning">⚠stale</span>}
        </td>
        <td className="text-[10px] text-text-muted capitalize">{mapping.mapped_by}</td>
      </tr>
      {showReasoning && mapping.ai_reasoning && (
        <tr>
          <td colSpan={8} className="px-4 py-3 bg-primary/5 border-l-2 border-primary/40">
            <p className="text-[11px] text-text-muted uppercase tracking-wider mb-1">AI Reasoning</p>
            <p className="text-xs text-text-secondary leading-relaxed">{mapping.ai_reasoning}</p>
            {mapping.candidate_matches && mapping.candidate_matches.length > 1 && (
              <div className="mt-2 flex flex-wrap gap-2">
                <span className="text-[10px] text-text-muted">Other candidates:</span>
                {mapping.candidate_matches.slice(1, 4).map((c, i) => (
                  <span key={i} className="text-[10px] px-1.5 py-0.5 rounded bg-surface-secondary text-text-muted">
                    {c.account_code} ({(c.similarity_score * 100).toFixed(0)}%)
                  </span>
                ))}
              </div>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

function StatPill({ label, value, color = "text-text-secondary" }: { label: string; value: number; color?: string }) {
  return (
    <span className="text-[10px] text-text-muted">
      {label}: <span className={cn("font-semibold", color)}>{value}</span>
    </span>
  );
}
function StatusChip({ status }: { status: string }) {
  const map: Record<string, { label: string; cls: string }> = {
    draft: { label: "Draft", cls: "bg-surface-secondary text-text-muted" },
    mapping: { label: "Mapping…", cls: "bg-warning/15 text-warning" },
    review: { label: "Review", cls: "bg-primary/15 text-primary" },
    approved: { label: "Approved", cls: "bg-success/15 text-success" },
    exported: { label: "Exported", cls: "bg-success/15 text-success" },
  };
  const s = map[status] || map.draft;
  return <span className={cn("px-1.5 py-0.5 rounded text-[9px] font-semibold uppercase", s.cls)}>{s.label}</span>;
}

/* ── Icons ── */
function ClockIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg>;
}
function ChevronIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><polyline points="9 18 15 12 9 6"/></svg>;
}
function SearchIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>;
}
function RefreshIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="23 4 23 10 17 10"/><polyline points="1 20 1 14 7 14"/><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"/></svg>;
}
function DownloadIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" y1="15" x2="12" y2="3"/></svg>;
}
function EditIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>;
}
function TrashIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>;
}
