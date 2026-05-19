"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useMappingStore } from "@/stores/mappingStore";
import { mappingsApi } from "@/lib/api";
import type { MappingResult } from "@/types";
import { cn, getConfidenceLevel, formatDate } from "@/lib/utils";

export default function ReviewQueuePage() {
  const { reviewMapping } = useMappingStore();
  const [queue, setQueue] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedItem, setSelectedItem] = useState<any>(null);
  const [comment, setComment] = useState("");
  const [actionLoading, setActionLoading] = useState(false);

  const loadQueue = useCallback(async () => {
    setLoading(true);
    try {
      const data = await mappingsApi.getReviewQueue();
      setQueue(data);
    } catch (e) {
      console.error("Failed to load review queue:", e);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadQueue(); }, [loadQueue]);

  const handleReview = async (mappingId: string, decision: string) => {
    setActionLoading(true);
    try {
      await mappingsApi.reviewMapping(mappingId, { decision, comment: comment || undefined });
      setQueue((prev) => prev.filter((m) => m.id !== mappingId));
      setSelectedItem(null);
      setComment("");
    } catch (e) {
      console.error("Review failed:", e);
    } finally {
      setActionLoading(false);
    }
  };

  const pendingCount = queue.length;

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <span className="w-8 h-8 rounded-lg bg-warning/20 flex items-center justify-center">
              <ReviewIcon className="w-5 h-5 text-warning" />
            </span>
            Review Queue
          </h1>
          <p className="text-sm text-text-secondary mt-1">
            Human review required for {pendingCount} low-confidence mappings
          </p>
        </div>
        <button onClick={loadQueue}
          className="px-3 py-2 text-sm rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors flex items-center gap-2">
          <RefreshIcon className="w-4 h-4" />
          Refresh
        </button>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-3 gap-4">
        <div className="glass-card px-5 py-4 text-center">
          <p className="text-3xl font-bold text-warning">{pendingCount}</p>
          <p className="text-xs text-text-muted mt-1 uppercase tracking-wider">Awaiting Review</p>
        </div>
        <div className="glass-card px-5 py-4 text-center">
          <p className="text-3xl font-bold text-text-secondary">
            {queue.filter((m) => m.confidence < 0.5).length}
          </p>
          <p className="text-xs text-text-muted mt-1 uppercase tracking-wider">Low Confidence (&lt;50%)</p>
        </div>
        <div className="glass-card px-5 py-4 text-center">
          <p className="text-3xl font-bold text-text-secondary">
            {queue.length > 0 ? `${(queue.reduce((sum, m) => sum + m.confidence, 0) / queue.length * 100).toFixed(0)}%` : "—"}
          </p>
          <p className="text-xs text-text-muted mt-1 uppercase tracking-wider">Avg Confidence</p>
        </div>
      </div>

      <div className="grid grid-cols-12 gap-6">
        {/* Queue List */}
        <div className="col-span-7">
          <div className="glass-card overflow-hidden">
            <div className="px-5 py-3 border-b border-border">
              <h2 className="text-sm font-semibold text-text-primary">Pending Review</h2>
            </div>

            {loading ? (
              <div className="p-6 space-y-3">
                {Array.from({ length: 6 }).map((_, i) => <div key={i} className="skeleton h-20 w-full" />)}
              </div>
            ) : queue.length === 0 ? (
              <div className="p-16 text-center">
                <CheckCircleIcon className="w-12 h-12 text-success mx-auto mb-4" />
                <p className="text-sm text-text-primary font-medium">All caught up!</p>
                <p className="text-xs text-text-muted mt-1">No mappings pending human review</p>
              </div>
            ) : (
              <div className="divide-y divide-border/30 max-h-[600px] overflow-y-auto">
                {queue.map((item: any) => (
                  <ReviewQueueCard
                    key={item.id}
                    item={item}
                    isSelected={selectedItem?.id === item.id}
                    onSelect={() => { setSelectedItem(item); setComment(""); }}
                    onQuickApprove={() => handleReview(item.id, "approved")}
                    onQuickReject={() => handleReview(item.id, "rejected")}
                  />
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Detail Panel */}
        <div className="col-span-5">
          {selectedItem ? (
            <ReviewDetailPanel
              item={selectedItem}
              comment={comment}
              onCommentChange={setComment}
              onApprove={() => handleReview(selectedItem.id, "approved")}
              onReject={() => handleReview(selectedItem.id, "rejected")}
              actionLoading={actionLoading}
            />
          ) : (
            <div className="glass-card p-12 text-center h-full flex flex-col items-center justify-center">
              <ReviewIcon className="w-10 h-10 text-text-muted mb-4" />
              <p className="text-sm text-text-muted">Select a mapping to review in detail</p>
            </div>
          )}
        </div>
      </div>

      {/* Mapping Relationship Graph */}
      {queue.length > 0 && <MappingRelationshipGraph items={queue.slice(0, 15)} />}
    </div>
  );
}

/* ── Review Queue Card ── */
function ReviewQueueCard({
  item, isSelected, onSelect, onQuickApprove, onQuickReject,
}: {
  item: any;
  isSelected: boolean;
  onSelect: () => void;
  onQuickApprove: () => void;
  onQuickReject: () => void;
}) {
  const level = getConfidenceLevel(item.confidence);
  return (
    <div
      onClick={onSelect}
      className={cn(
        "px-5 py-4 cursor-pointer transition-colors",
        isSelected ? "bg-primary/8 border-l-2 border-primary" : "hover:bg-surface-secondary/40"
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2 mb-1">
            <span className={cn("px-2 py-0.5 rounded-full text-[10px] font-semibold", `confidence-${level}`)}>
              {(item.confidence * 100).toFixed(0)}%
            </span>
            <span className="text-[10px] text-text-muted">Session: {item.session_id?.slice(0, 8)}...</span>
          </div>
          <div className="flex items-center gap-2 text-sm">
            <span className="font-mono text-primary text-xs">{item.source?.code}</span>
            <span className="text-text-muted">→</span>
            <span className="font-mono text-xs text-text-secondary">{item.target?.code || "?"}</span>
          </div>
          <p className="text-xs text-text-secondary truncate mt-0.5">{item.source?.description}</p>
          {item.ai_reasoning && (
            <p className="text-[11px] text-text-muted truncate mt-1 italic">"{item.ai_reasoning.slice(0, 80)}..."</p>
          )}
        </div>
        <div className="flex flex-col gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
          <button onClick={onQuickApprove}
            className="px-2.5 py-1 text-[10px] rounded bg-success/15 text-success hover:bg-success/25 transition-colors">
            ✓ Accept
          </button>
          <button onClick={onQuickReject}
            className="px-2.5 py-1 text-[10px] rounded bg-danger/15 text-danger hover:bg-danger/25 transition-colors">
            ✕ Reject
          </button>
        </div>
      </div>
    </div>
  );
}

/* ── Review Detail Panel ── */
function ReviewDetailPanel({
  item, comment, onCommentChange, onApprove, onReject, actionLoading,
}: {
  item: any;
  comment: string;
  onCommentChange: (v: string) => void;
  onApprove: () => void;
  onReject: () => void;
  actionLoading: boolean;
}) {
  const level = getConfidenceLevel(item.confidence);

  return (
    <div className="glass-card overflow-hidden flex flex-col">
      <div className="px-5 py-3 border-b border-border">
        <h3 className="text-sm font-semibold text-text-primary">Review Details</h3>
      </div>
      <div className="flex-1 overflow-y-auto p-5 space-y-5">
        {/* Source */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Source Account</p>
          <div className="bg-surface-secondary rounded-lg p-3">
            <p className="font-mono text-primary text-sm">{item.source?.code}</p>
            <p className="text-sm text-text-primary mt-1">{item.source?.description}</p>
            <p className="text-xs text-text-muted mt-1">Type: {item.source?.type || "N/A"}</p>
          </div>
        </div>

        {/* Arrow */}
        <div className="flex items-center justify-center">
          <div className="flex items-center gap-2">
            <div className="w-16 h-0.5 bg-border" />
            <ArrowIcon className="w-5 h-5 text-text-muted" />
            <div className="w-16 h-0.5 bg-border" />
          </div>
        </div>

        {/* Target */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Suggested Target</p>
          {item.target ? (
            <div className="bg-surface-secondary rounded-lg p-3 border border-primary/30">
              <p className="font-mono text-sm">{item.target.code}</p>
              <p className="text-sm text-text-primary mt-1">{item.target.description}</p>
              <p className="text-xs text-text-muted mt-1">Type: {item.target.type || "N/A"}</p>
            </div>
          ) : (
            <div className="bg-surface-secondary rounded-lg p-3 text-sm text-text-muted">No target suggested</div>
          )}
        </div>

        {/* Confidence */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Confidence Score</p>
          <div className="flex items-center gap-3">
            <span className={cn("px-2 py-0.5 rounded-full text-[11px] font-semibold", `confidence-${level}`)}>
              {(item.confidence * 100).toFixed(1)}%
            </span>
            <div className="flex-1 bg-surface-secondary rounded-full h-2">
              <div
                className={cn("h-2 rounded-full transition-all",
                  item.confidence >= 0.9 ? "bg-success" : item.confidence >= 0.75 ? "bg-warning" : "bg-danger"
                )}
                style={{ width: `${item.confidence * 100}%` }}
              />
            </div>
          </div>
        </div>

        {/* AI Reasoning */}
        {item.ai_reasoning && (
          <div>
            <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">AI Reasoning</p>
            <div className="bg-surface-secondary rounded-lg p-3 text-sm text-text-secondary leading-relaxed">
              {item.ai_reasoning}
            </div>
          </div>
        )}

        {/* Review comment */}
        <div>
          <p className="text-[10px] text-text-muted uppercase tracking-wider mb-2">Review Comment (optional)</p>
          <textarea
            value={comment}
            onChange={(e) => onCommentChange(e.target.value)}
            placeholder="Add a comment about this mapping decision..."
            rows={3}
            className="w-full bg-surface-secondary border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary resize-none"
          />
        </div>
      </div>

      {/* Actions */}
      <div className="px-5 py-4 border-t border-border flex gap-3">
        <button
          onClick={onApprove}
          disabled={actionLoading}
          className="flex-1 py-2.5 text-sm rounded-lg bg-success/20 text-success hover:bg-success/30 transition-colors disabled:opacity-50 font-medium"
        >
          ✓ Approve Mapping
        </button>
        <button
          onClick={onReject}
          disabled={actionLoading}
          className="flex-1 py-2.5 text-sm rounded-lg bg-danger/20 text-danger hover:bg-danger/30 transition-colors disabled:opacity-50 font-medium"
        >
          ✕ Reject
        </button>
      </div>
    </div>
  );
}

/* ── Mapping Relationship Graph (SVG-based) ── */
function MappingRelationshipGraph({ items }: { items: any[] }) {
  const W = 700, H = 320;
  const srcX = 80, tgtX = 620;
  const rowH = Math.min(40, (H - 40) / Math.max(items.length, 1));

  return (
    <div className="glass-card overflow-hidden">
      <div className="px-5 py-3 border-b border-border">
        <h2 className="text-sm font-semibold text-text-primary">Mapping Relationships Visualization</h2>
        <p className="text-xs text-text-muted mt-0.5">Showing top {items.length} pending review mappings</p>
      </div>
      <div className="p-4 overflow-x-auto">
        <svg width={W} height={H} className="font-mono">
          {/* Column labels */}
          <text x={srcX} y={20} textAnchor="middle" className="fill-text-muted text-[10px]" fontSize={11} fill="#94A3B8">
            SOURCE
          </text>
          <text x={tgtX} y={20} textAnchor="middle" className="fill-text-muted text-[10px]" fontSize={11} fill="#94A3B8">
            TARGET
          </text>

          {items.map((item, i) => {
            const y = 40 + i * rowH + rowH / 2;
            const conf = item.confidence;
            const color = conf >= 0.9 ? "#22C55E" : conf >= 0.75 ? "#FACC15" : "#EF4444";
            const opacity = 0.3 + conf * 0.7;
            const strokeWidth = 1 + conf * 2;

            return (
              <g key={item.id}>
                {/* Connection line */}
                <path
                  d={`M ${srcX + 90} ${y} C ${(srcX + tgtX) / 2} ${y}, ${(srcX + tgtX) / 2} ${y}, ${tgtX - 90} ${y}`}
                  stroke={color}
                  strokeWidth={strokeWidth}
                  strokeOpacity={opacity}
                  fill="none"
                />

                {/* Confidence dot on line */}
                <circle
                  cx={(srcX + tgtX) / 2}
                  cy={y}
                  r={4}
                  fill={color}
                  fillOpacity={opacity}
                />
                <text
                  x={(srcX + tgtX) / 2}
                  y={y - 7}
                  textAnchor="middle"
                  fontSize={9}
                  fill={color}
                  fillOpacity={0.9}
                >
                  {(conf * 100).toFixed(0)}%
                </text>

                {/* Source node */}
                <rect
                  x={srcX - 80}
                  y={y - rowH / 2 + 2}
                  width={160}
                  height={rowH - 4}
                  rx={4}
                  fill="#162544"
                  stroke="#22355F"
                  strokeWidth={1}
                />
                <text x={srcX} y={y - 2} textAnchor="middle" fontSize={9} fill="#3B82F6" fontFamily="monospace">
                  {(item.source?.code || "").slice(0, 12)}
                </text>
                <text x={srcX} y={y + 9} textAnchor="middle" fontSize={8} fill="#94A3B8">
                  {(item.source?.description || "").slice(0, 16)}
                </text>

                {/* Target node */}
                {item.target && (
                  <>
                    <rect
                      x={tgtX - 80}
                      y={y - rowH / 2 + 2}
                      width={160}
                      height={rowH - 4}
                      rx={4}
                      fill="#162544"
                      stroke={color}
                      strokeWidth={1}
                      strokeOpacity={0.5}
                    />
                    <text x={tgtX} y={y - 2} textAnchor="middle" fontSize={9} fill="#F8FAFC" fontFamily="monospace">
                      {(item.target?.code || "").slice(0, 12)}
                    </text>
                    <text x={tgtX} y={y + 9} textAnchor="middle" fontSize={8} fill="#94A3B8">
                      {(item.target?.description || "").slice(0, 16)}
                    </text>
                  </>
                )}
              </g>
            );
          })}
        </svg>

        {/* Legend */}
        <div className="flex items-center gap-6 mt-3 px-2">
          {[
            { color: "#22C55E", label: "High (≥90%)" },
            { color: "#FACC15", label: "Medium (75-89%)" },
            { color: "#EF4444", label: "Low (<75%)" },
          ].map((l) => (
            <div key={l.label} className="flex items-center gap-1.5">
              <div className="w-3 h-0.5" style={{ backgroundColor: l.color }} />
              <span className="text-[10px] text-text-muted">{l.label}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ── Icons ── */
function ReviewIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/></svg>;
}
function RefreshIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M23 4v6h-6"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>;
}
function CheckCircleIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><polyline points="22 4 12 14.01 9 11.01"/></svg>;
}
function ArrowIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>;
}
