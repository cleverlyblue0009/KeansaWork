"use client";

import React, { useEffect, useState } from "react";
import { cn } from "@/lib/utils";
import type { ImpactReport, ImpactItem } from "@/types";

interface ImpactPanelProps {
  report: ImpactReport;
  onDismiss: () => void;
  onRemap?: (sessionId: string) => void;
  enrichmentStatus?: "pending" | "running" | "done";
  enrichedCount?: number;
}

export function ImpactPanel({ report, onDismiss, onRemap, enrichmentStatus, enrichedCount }: ImpactPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const hasCritical = report.critical > 0;

  // Auto-dismiss after 20 seconds if no critical items
  useEffect(() => {
    if (hasCritical) return;
    const t = setTimeout(onDismiss, 20_000);
    return () => clearTimeout(t);
  }, [hasCritical, onDismiss]);

  const shown = expanded ? report.items : report.items.slice(0, 5);

  return (
    <div className={cn(
      "fixed bottom-6 left-1/2 -translate-x-1/2 z-50 w-[680px] max-w-[95vw]",
      "glass-card shadow-2xl border border-border/60",
      "animate-slide-up"
    )}>
      {/* Header */}
      <div className="px-5 py-3 border-b border-border flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold text-text-primary">Impact Analysis</span>
          <span className="text-xs text-text-muted">
            {report.change_type}: <em>{report.old_value ?? "—"}</em> → <em>{report.new_value ?? "—"}</em> on {report.account_code}
          </span>
        </div>
        <button onClick={onDismiss} className="text-text-muted hover:text-text-primary transition-colors text-sm">✕</button>
      </div>

      {/* Stats chips */}
      <div className="px-5 py-3 flex items-center gap-2 border-b border-border/50">
        <Chip count={report.improved} label="improved" color="text-green-400 bg-green-500/10" icon="↑" />
        <Chip count={report.stable} label="stable" color="text-blue-400 bg-blue-500/10" icon="~" />
        <Chip count={report.degraded} label="degraded" color="text-amber-400 bg-amber-500/10" icon="↓" />
        <Chip count={report.critical} label="critical" color="text-red-400 bg-red-500/10" icon="⚠" />
        <span className="text-xs text-text-muted ml-auto">{report.affected} mapping{report.affected !== 1 ? "s" : ""} affected</span>
      </div>

      {/* Mappings list */}
      {report.items.length > 0 && (
        <div className="max-h-48 overflow-y-auto divide-y divide-border/30">
          {shown.map((item) => (
            <ImpactRow key={item.mapping_id} item={item} onRemap={onRemap} />
          ))}
          {report.items.length > 5 && (
            <button
              onClick={() => setExpanded((e) => !e)}
              className="w-full px-5 py-2 text-xs text-primary hover:text-primary/80 text-left"
            >
              {expanded ? "Show less" : `View all ${report.items.length} affected mappings`}
            </button>
          )}
        </div>
      )}

      {/* LLM enrichment status */}
      {enrichmentStatus && enrichmentStatus !== "done" && (
        <div className="px-5 py-2 border-t border-border/50 flex items-center gap-2">
          <span className="w-3 h-3 border-2 border-primary border-t-transparent rounded-full animate-spin shrink-0" />
          <span className="text-xs text-text-secondary">
            LLM is enriching {hasCritical ? "critical and degraded" : "affected"} mappings in background...
          </span>
        </div>
      )}
      {enrichmentStatus === "done" && enrichedCount !== undefined && (
        <div className="px-5 py-2 border-t border-border/50">
          <span className="text-xs text-green-400">LLM enrichment complete — {enrichedCount} mapping{enrichedCount !== 1 ? "s" : ""} upgraded</span>
        </div>
      )}
    </div>
  );
}

function Chip({ count, label, color, icon }: { count: number; label: string; color: string; icon: string }) {
  if (count === 0) return null;
  return (
    <span className={cn("flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium", color)}>
      <span>{icon}</span> {count} {label}
    </span>
  );
}

function ImpactRow({ item, onRemap }: { item: ImpactItem; onRemap?: (sessionId: string) => void }) {
  const impactColors: Record<string, string> = {
    improved: "text-green-400",
    stable: "text-blue-400",
    degraded: "text-amber-400",
    critical: "text-red-400",
  };
  const pct = (v: number) => `${Math.round(v * 100)}%`;

  return (
    <div className="px-5 py-2.5 flex items-center gap-3">
      <span className={cn("text-[10px] font-semibold w-14 shrink-0", impactColors[item.impact])}>
        {item.impact.toUpperCase()}
      </span>
      <div className="flex-1 min-w-0">
        <p className="text-xs text-text-secondary truncate">{item.session_name}</p>
        <p className="text-[10px] text-text-muted font-mono">
          {item.source_code} → {item.target_code || "—"}
        </p>
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        <ConfBadge value={item.old_confidence} />
        <span className="text-text-muted text-xs">→</span>
        <ConfBadge value={item.new_confidence} highlight />
      </div>
      {(item.impact === "critical" || item.impact === "degraded") && onRemap && (
        <button
          onClick={() => onRemap(item.session_id)}
          className="px-2 py-0.5 rounded bg-primary/20 text-primary text-[10px] hover:bg-primary/30 transition-colors shrink-0"
        >
          Re-map
        </button>
      )}
    </div>
  );
}

function ConfBadge({ value, highlight }: { value: number; highlight?: boolean }) {
  const pct = Math.round(value * 100);
  const color = pct >= 85 ? "text-green-400" : pct >= 70 ? "text-amber-400" : "text-red-400";
  return (
    <span className={cn("text-xs font-mono font-semibold", color, highlight && "ring-1 ring-inset ring-current/30 rounded px-1")}>
      {pct}%
    </span>
  );
}
