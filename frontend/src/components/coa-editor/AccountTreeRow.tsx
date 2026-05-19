"use client";

import React, { useState, useEffect, useRef } from "react";
import { cn, formatDate } from "@/lib/utils";
import { navigate } from "@/lib/navigation";
import type { AccountTreeNode } from "@/types";

const INDENT_PX = 24;

const DEPTH_COLORS = [
  "border-transparent",               // depth 0 — root, no connector
  "border-l-2 border-teal-500/60",    // depth 1
  "border-l-2 border-purple-500/50",  // depth 2
  "border-l-2 border-gray-500/40",    // depth 3+
];

interface AccountTreeRowProps {
  node: AccountTreeNode;
  isExpanded: boolean;
  isEditing: boolean;
  onToggle: () => void;
  onStartEdit: () => void;
  onCancelEdit: () => void;
  onSaveEdit: (patch: { description?: string; account_type?: string; parent_code?: string }) => void;
  onAddChild: () => void;
  onDelete: () => void;
}

export function AccountTreeRow({
  node, isExpanded, isEditing,
  onToggle, onStartEdit, onCancelEdit, onSaveEdit,
  onAddChild, onDelete,
}: AccountTreeRowProps) {
  const depth = node.depth ?? node.hierarchy_level ?? 0;
  const hasChildren = (node.child_count ?? 0) > 0 || (node.children?.length ?? 0) > 0;

  const [draft, setDraft] = useState({ description: node.description, account_type: node.account_type || "", parent_code: node.parent_code || "" });
  useEffect(() => {
    setDraft({ description: node.description, account_type: node.account_type || "", parent_code: node.parent_code || "" });
  }, [node.description, node.account_type, node.parent_code, isEditing]);

  const descRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (isEditing) descRef.current?.focus(); }, [isEditing]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") onSaveEdit(draft);
    if (e.key === "Escape") onCancelEdit();
  };

  const depthColorClass = DEPTH_COLORS[Math.min(depth, DEPTH_COLORS.length - 1)];
  const syncDot = node.sync_status === "synced" ? "bg-green-500" : node.sync_status === "stale" ? "bg-amber-400" : "bg-red-500";
  const syncLabel = node.sync_status === "synced" ? "Synced" : node.sync_status === "stale" ? "Stale" : "Conflict";

  return (
    <tr
      className={cn(
        "group border-b border-border/30 transition-colors",
        depth === 0 ? "bg-surface-secondary/40 font-semibold" : "hover:bg-surface-secondary/20",
        isEditing && "bg-primary/5 ring-1 ring-inset ring-primary/20",
      )}
    >
      {/* Indent + chevron */}
      <td className="w-8 pr-0" style={{ paddingLeft: depth * INDENT_PX }}>
        {hasChildren ? (
          <button
            onClick={onToggle}
            onKeyDown={(e) => { if (e.key === " " || e.key === "Enter") onToggle(); }}
            className="p-0.5 rounded hover:bg-surface-secondary transition-colors"
          >
            <ChevronIcon
              className={cn("w-3.5 h-3.5 text-text-muted transition-transform", isExpanded && "rotate-90")}
            />
          </button>
        ) : (
          <span className="w-4 inline-block" />
        )}
      </td>

      {/* Account Code */}
      <td className={cn("font-mono text-xs", depthColorClass)}>
        <div className="flex items-center gap-1.5">
          <span className={cn("text-primary", depth === 0 && "text-primary font-bold")}>
            {node.account_code}
          </span>
          {hasChildren && !isEditing && (
            <span className="px-1 py-0 rounded bg-surface-secondary text-text-muted text-[10px]">
              {node.child_count}
            </span>
          )}
        </div>
      </td>

      {/* Description */}
      <td className="max-w-xs">
        {isEditing ? (
          <input
            ref={descRef}
            value={draft.description}
            onChange={(e) => setDraft((d) => ({ ...d, description: e.target.value }))}
            onKeyDown={handleKeyDown}
            className="w-full bg-surface-secondary border border-primary/40 rounded px-2 py-0.5 text-sm text-text-primary outline-none"
            placeholder="Description"
          />
        ) : (
          <span
            className="text-sm text-text-primary truncate block max-w-xs cursor-default"
            title={node.description}
            onDoubleClick={onStartEdit}
          >
            {node.description}
          </span>
        )}
      </td>

      {/* Type */}
      <td className="w-24">
        {isEditing ? (
          <input
            value={draft.account_type}
            onChange={(e) => setDraft((d) => ({ ...d, account_type: e.target.value }))}
            onKeyDown={handleKeyDown}
            className="w-full bg-surface-secondary border border-border rounded px-2 py-0.5 text-xs text-text-primary outline-none"
            placeholder="Type"
            tabIndex={0}
          />
        ) : (
          <TypeBadge type={node.account_type} />
        )}
      </td>

      {/* Sync Status */}
      <td className="w-24">
        <div className="flex items-center gap-1.5">
          <span className={cn("w-1.5 h-1.5 rounded-full shrink-0", syncDot)} />
          <span className={cn("text-xs", node.sync_status === "synced" ? "text-green-400" : node.sync_status === "stale" ? "text-amber-400" : "text-red-400")}>
            {syncLabel}
          </span>
        </div>
      </td>

      {/* Mappings */}
      <td className="w-24">
        {(node.mapping_count ?? 0) > 0 ? (
          <button
            onClick={() => navigate(`/mapping-history?account_id=${node.id}`)}
            className="text-xs text-primary hover:underline"
          >
            {node.mapping_count} mapping{node.mapping_count !== 1 ? "s" : ""}
          </button>
        ) : (
          <span className="text-xs text-text-muted">—</span>
        )}
      </td>

      {/* Last modified */}
      <td className="w-28 text-xs text-text-muted">
        {node.updated_at ? formatDate(node.updated_at) : "—"}
      </td>

      {/* Actions */}
      <td className="w-28">
        {isEditing ? (
          <div className="flex items-center gap-1">
            <button
              onClick={() => onSaveEdit(draft)}
              className="px-2 py-0.5 rounded bg-green-600/80 text-white text-[11px] hover:bg-green-600 transition-colors"
            >
              Save
            </button>
            <button
              onClick={onCancelEdit}
              className="px-2 py-0.5 rounded bg-surface-secondary text-text-muted text-[11px] hover:text-text-primary transition-colors"
            >
              Cancel
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity">
            <ActionBtn title="Edit" onClick={onStartEdit}><EditIcon className="w-3.5 h-3.5" /></ActionBtn>
            <ActionBtn title="Add child" onClick={onAddChild}><PlusIcon className="w-3.5 h-3.5" /></ActionBtn>
            <ActionBtn title="Delete" onClick={onDelete} danger><TrashIcon className="w-3.5 h-3.5" /></ActionBtn>
          </div>
        )}
      </td>
    </tr>
  );
}


/* ── New account inline row ──────────────────────────────────────── */

interface NewAccountRowProps {
  parentCode: string | null;
  depth: number;
  parentType?: string;
  onSave: (data: { account_code: string; description: string; account_type?: string; parent_code?: string }) => void;
  onCancel: () => void;
  error?: string | null;
}

export function NewAccountRow({ parentCode, depth, parentType, onSave, onCancel, error }: NewAccountRowProps) {
  const [code, setCode] = useState("");
  const [desc, setDesc] = useState("");
  const [type, setType] = useState(parentType || "");
  const codeRef = useRef<HTMLInputElement>(null);
  useEffect(() => { codeRef.current?.focus(); }, []);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter") onSave({ account_code: code.trim(), description: desc.trim(), account_type: type.trim() || undefined, parent_code: parentCode || undefined });
    if (e.key === "Escape") onCancel();
  };

  return (
    <tr className="bg-primary/5 ring-1 ring-inset ring-primary/30">
      <td style={{ paddingLeft: depth * INDENT_PX }}>
        <PlusIcon className="w-3.5 h-3.5 text-primary" />
      </td>
      <td>
        <input
          ref={codeRef}
          value={code}
          onChange={(e) => setCode(e.target.value)}
          onKeyDown={handleKeyDown}
          className="w-full bg-surface-secondary border border-primary/40 rounded px-2 py-0.5 text-xs font-mono text-primary outline-none"
          placeholder="Account Code *"
        />
        {error && <p className="text-[10px] text-red-400 mt-0.5">{error}</p>}
      </td>
      <td>
        <input
          value={desc}
          onChange={(e) => setDesc(e.target.value)}
          onKeyDown={handleKeyDown}
          className="w-full bg-surface-secondary border border-border rounded px-2 py-0.5 text-sm text-text-primary outline-none"
          placeholder="Description"
        />
      </td>
      <td>
        <input
          value={type}
          onChange={(e) => setType(e.target.value)}
          onKeyDown={handleKeyDown}
          className="w-full bg-surface-secondary border border-border rounded px-2 py-0.5 text-xs text-text-primary outline-none"
          placeholder="Type"
        />
      </td>
      <td colSpan={4}>
        <div className="flex gap-1">
          <button
            onClick={() => onSave({ account_code: code.trim(), description: desc.trim(), account_type: type.trim() || undefined, parent_code: parentCode || undefined })}
            className="px-2 py-0.5 rounded bg-primary text-white text-[11px] hover:bg-primary/90"
          >
            Save
          </button>
          <button onClick={onCancel} className="px-2 py-0.5 rounded bg-surface-secondary text-text-muted text-[11px] hover:text-text-primary">
            Cancel
          </button>
        </div>
      </td>
    </tr>
  );
}


/* ── Delete confirmation modal ───────────────────────────────────── */

interface DeleteModalProps {
  node: AccountTreeNode;
  childrenCount: number;
  onConfirm: (action: "reparent" | "cascade") => void;
  onCancel: () => void;
}

export function DeleteConfirmModal({ node, childrenCount, onConfirm, onCancel }: DeleteModalProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50">
      <div className="glass-card p-6 w-96 space-y-4">
        <h3 className="text-sm font-semibold text-text-primary">Delete Account</h3>
        {childrenCount > 0 ? (
          <>
            <p className="text-xs text-text-secondary">
              <strong>{node.account_code}</strong> has <strong>{childrenCount} children</strong>. What should happen to them?
            </p>
            <div className="space-y-2">
              <button
                onClick={() => onConfirm("reparent")}
                className="w-full px-3 py-2 rounded-lg bg-primary/20 text-primary text-xs text-left hover:bg-primary/30 transition-colors"
              >
                Re-parent children to this account's parent
              </button>
              <button
                onClick={() => onConfirm("cascade")}
                className="w-full px-3 py-2 rounded-lg bg-red-500/10 text-red-400 text-xs text-left hover:bg-red-500/20 transition-colors"
              >
                Delete all children recursively
              </button>
            </div>
          </>
        ) : (
          <p className="text-xs text-text-secondary">
            Delete <strong>{node.account_code} — {node.description}</strong>? This will affect{" "}
            <strong>{node.mapping_count ?? 0} mapping(s)</strong>.
          </p>
        )}
        <div className="flex gap-2 pt-2">
          <button onClick={onCancel} className="flex-1 px-3 py-1.5 rounded-lg bg-surface-secondary text-text-muted text-xs hover:text-text-primary transition-colors">
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}


/* ── Sub-components ──────────────────────────────────────────────── */

function TypeBadge({ type }: { type?: string | null }) {
  if (!type) return <span className="text-xs text-text-muted">Untyped</span>;
  const cls = type === "BS" ? "bg-blue-500/15 text-blue-400" :
              type === "PL" ? "bg-purple-500/15 text-purple-400" :
              type === "R&D" ? "bg-indigo-500/15 text-indigo-400" :
              "bg-surface-secondary text-text-secondary";
  return <span className={cn("px-1.5 py-0.5 rounded text-[10px] font-semibold", cls)}>{type}</span>;
}

function ActionBtn({ title, onClick, danger, children }: { title: string; onClick: () => void; danger?: boolean; children: React.ReactNode }) {
  return (
    <button
      title={title}
      onClick={onClick}
      className={cn(
        "p-1 rounded transition-colors",
        danger ? "text-text-muted hover:text-red-400" : "text-text-muted hover:text-primary"
      )}
    >
      {children}
    </button>
  );
}

function ChevronIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5"><polyline points="9 18 15 12 9 6" /></svg>;
}
function EditIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>;
}
function PlusIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>;
}
function TrashIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>;
}
