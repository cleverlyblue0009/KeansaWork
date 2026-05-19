"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useCOAStore } from "@/stores/coaStore";
import { coaApi } from "@/lib/api";
import { useCOAEditor } from "@/hooks/useCOAEditor";
import type { AccountTreeNode, UploadedFile, ImpactItem } from "@/types";
import { cn } from "@/lib/utils";

export default function AccountTreePage() {
  const { files, fetchFiles } = useCOAStore();
  const [selectedFile, setSelectedFile] = useState<UploadedFile | null>(null);
  const [treeData, setTreeData] = useState<AccountTreeNode[]>([]);
  const [loading, setLoading] = useState(false);
  const [expandedNodes, setExpandedNodes] = useState<Set<string>>(new Set());
  const [searchQuery, setSearchQuery] = useState("");

  const loadTree = useCallback(async (fileId: string) => {
    setLoading(true);
    try {
      const tree = await coaApi.getTree(fileId);
      setTreeData(tree as AccountTreeNode[]);
      const firstLevel = new Set(
        (tree as AccountTreeNode[])
          .filter((n: AccountTreeNode) => n.children?.length > 0)
          .map((n: AccountTreeNode) => n.id),
      );
      setExpandedNodes(firstLevel);
    } catch (e) {
      console.error("Failed to load tree:", e);
    } finally {
      setLoading(false);
    }
  }, []);

  const {
    selectedNode,
    editState,
    impactData,
    isLoadingImpact,
    isSaving,
    selectNode,
    startEdit,
    updateDraft,
    fetchImpact,
    saveEdit,
    cancelEdit,
    closeImpact,
  } = useCOAEditor((accountId) => {
    // Reload the tree after a save to reflect updated values
    if (selectedFile) loadTree(selectedFile.id);
  });

  useEffect(() => { fetchFiles(); }, [fetchFiles]);

  const toggleNode = (id: string) => {
    setExpandedNodes((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const expandAll = () => {
    const all = new Set<string>();
    const collect = (nodes: AccountTreeNode[]) => {
      nodes.forEach((n) => {
        if (n.children?.length > 0) { all.add(n.id); collect(n.children); }
      });
    };
    collect(treeData);
    setExpandedNodes(all);
  };

  const readyFiles = files.filter((f) => f.status === "ready");

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <span className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
              <TreeIcon className="w-5 h-5 text-primary" />
            </span>
            Account Hierarchy Tree
          </h1>
          <p className="text-sm text-text-secondary mt-1">
            Hierarchical view — double-click any row to edit inline. Changes show real-time mapping impact.
          </p>
        </div>
        {treeData.length > 0 && (
          <div className="flex items-center gap-2">
            <button
              onClick={expandAll}
              className="px-3 py-1.5 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors"
            >
              Expand All
            </button>
            <button
              onClick={() => setExpandedNodes(new Set())}
              className="px-3 py-1.5 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors"
            >
              Collapse All
            </button>
          </div>
        )}
      </div>

      {/* File selector */}
      <div className="glass-card p-5">
        <p className="text-xs text-text-muted mb-3 uppercase tracking-wider font-semibold">Select File</p>
        <div className="flex flex-wrap gap-2">
          {readyFiles.map((f) => (
            <button
              key={f.id}
              onClick={() => { setSelectedFile(f); loadTree(f.id); selectNode(null); }}
              className={cn(
                "px-3 py-2 text-sm rounded-lg border transition-colors",
                selectedFile?.id === f.id
                  ? "bg-primary text-white border-primary"
                  : "bg-surface-secondary border-border text-text-secondary hover:text-text-primary",
              )}
            >
              {f.original_filename}
              <span className="ml-2 text-xs opacity-70">{f.row_count} accounts</span>
            </button>
          ))}
          {readyFiles.length === 0 && (
            <p className="text-sm text-text-muted">No ready files. Upload and process files in Chart of Accounts first.</p>
          )}
        </div>
      </div>

      {/* Search */}
      {treeData.length > 0 && (
        <div className="relative">
          <SearchIcon className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-text-muted" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search accounts in tree..."
            className="w-full bg-surface border border-border rounded-lg pl-10 pr-4 py-2.5 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary"
          />
        </div>
      )}

      {/* Tree */}
      {loading ? (
        <div className="glass-card p-8">
          <div className="space-y-3">
            {Array.from({ length: 10 }).map((_, i) => (
              <div
                key={i}
                className="skeleton h-8 w-full"
                style={{ marginLeft: `${(i % 3) * 24}px`, width: `${100 - (i % 3) * 10}%` }}
              />
            ))}
          </div>
        </div>
      ) : treeData.length > 0 ? (
        <div className="glass-card overflow-hidden">
          <div className="px-5 py-3 border-b border-border flex items-center justify-between">
            <h2 className="text-sm font-semibold text-text-primary">
              {selectedFile?.original_filename} — Hierarchy View
            </h2>
            <div className="flex items-center gap-3">
              <span className="text-xs text-text-muted">{treeData.length} root accounts</span>
              <span className="text-[11px] text-text-muted bg-surface-secondary px-2 py-0.5 rounded">
                Double-click a row to edit
              </span>
            </div>
          </div>
          <div className="overflow-auto max-h-[520px] p-3">
            {treeData.map((node) => (
              <AccountTreeRow
                key={node.id}
                node={node}
                depth={0}
                expanded={expandedNodes}
                selectedId={selectedNode?.id}
                editState={editState}
                onToggle={toggleNode}
                onSelect={selectNode}
                onStartEdit={startEdit}
                onUpdateDraft={updateDraft}
                onFetchImpact={fetchImpact}
                onSaveEdit={saveEdit}
                onCancelEdit={cancelEdit}
                searchQuery={searchQuery}
                isSaving={isSaving}
              />
            ))}
          </div>
        </div>
      ) : selectedFile ? (
        <div className="glass-card p-12 text-center">
          <TreeIcon className="w-12 h-12 text-text-muted mx-auto mb-4" />
          <p className="text-sm text-text-muted">No account hierarchy data found for this file</p>
        </div>
      ) : null}

      {/* Impact Panel — slides up from bottom */}
      {(impactData || isLoadingImpact) && editState && (
        <ImpactPanel
          impact={impactData}
          isLoading={isLoadingImpact}
          editState={editState}
          onClose={closeImpact}
          onSave={saveEdit}
          onCancel={cancelEdit}
          isSaving={isSaving}
        />
      )}
    </div>
  );
}

/* ── Account Tree Row with Inline Editing ── */
function AccountTreeRow({
  node, depth, expanded, selectedId, editState,
  onToggle, onSelect, onStartEdit, onUpdateDraft, onFetchImpact,
  onSaveEdit, onCancelEdit, searchQuery, isSaving,
}: {
  node: AccountTreeNode;
  depth: number;
  expanded: Set<string>;
  selectedId?: string;
  editState: any;
  onToggle: (id: string) => void;
  onSelect: (node: AccountTreeNode) => void;
  onStartEdit: (node: AccountTreeNode, field: "description" | "account_code" | "account_type") => void;
  onUpdateDraft: (v: string) => void;
  onFetchImpact: () => void;
  onSaveEdit: () => void;
  onCancelEdit: () => void;
  searchQuery: string;
  isSaving: boolean;
}) {
  const hasChildren = node.children?.length > 0;
  const isExpanded = expanded.has(node.id);
  const isSelected = selectedId === node.id;
  const isEditing = editState?.accountId === node.id;

  const matchesSearch = searchQuery
    ? node.description.toLowerCase().includes(searchQuery.toLowerCase()) ||
      node.account_code.toLowerCase().includes(searchQuery.toLowerCase())
    : true;

  if (!matchesSearch && !hasChildren) return null;

  const handleDoubleClick = (field: "description" | "account_code" | "account_type") => {
    onSelect(node);
    onStartEdit(node, field);
  };

  const isEditingField = (f: string) => isEditing && editState?.field === f;

  return (
    <div>
      <div
        className={cn(
          "flex items-center gap-2 px-3 py-2 rounded-lg transition-colors group cursor-pointer",
          isSelected ? "bg-primary/10 border border-primary/20" : "hover:bg-surface-secondary/60",
          !matchesSearch && "opacity-40",
        )}
        style={{ paddingLeft: `${12 + depth * 20}px` }}
        onClick={() => { onSelect(node); if (hasChildren) onToggle(node.id); }}
      >
        {/* Expand toggle */}
        <span className="w-4 h-4 shrink-0 flex items-center justify-center">
          {hasChildren ? (
            <ChevronIcon
              className={cn("w-3.5 h-3.5 text-text-muted transition-transform", isExpanded && "rotate-90")}
            />
          ) : (
            <span className="w-1.5 h-1.5 rounded-full bg-border" />
          )}
        </span>

        {/* Account code — inline editable */}
        <span className="shrink-0">
          {isEditingField("account_code") ? (
            <InlineInput
              value={editState.draftValue}
              onChange={onUpdateDraft}
              onBlur={onFetchImpact}
              onEnter={async () => { onFetchImpact(); }}
              onEscape={onCancelEdit}
              className="w-24 font-mono text-xs"
            />
          ) : (
            <span
              className={cn("font-mono text-xs", hasChildren ? "text-primary font-semibold" : "text-text-secondary")}
              onDoubleClick={(e) => { e.stopPropagation(); handleDoubleClick("account_code"); }}
            >
              {node.account_code}
            </span>
          )}
        </span>

        {/* Description — inline editable */}
        <span className="flex-1 min-w-0">
          {isEditingField("description") ? (
            <InlineInput
              value={editState.draftValue}
              onChange={onUpdateDraft}
              onBlur={onFetchImpact}
              onEnter={async () => { onFetchImpact(); }}
              onEscape={onCancelEdit}
              className="w-full text-sm"
            />
          ) : (
            <span
              className={cn("text-sm truncate block", hasChildren ? "text-text-primary font-medium" : "text-text-secondary")}
              onDoubleClick={(e) => { e.stopPropagation(); handleDoubleClick("description"); }}
              title={node.description}
            >
              {node.description}
            </span>
          )}
        </span>

        {/* Type badge */}
        {node.account_type && (
          <span
            className={cn(
              "px-1.5 py-0.5 rounded text-[9px] font-semibold shrink-0 cursor-pointer",
              node.account_type === "BS" ? "bg-blue-500/15 text-blue-400" :
              node.account_type === "PL" ? "bg-purple-500/15 text-purple-400" :
              "bg-surface-secondary text-text-muted",
            )}
            onDoubleClick={(e) => { e.stopPropagation(); handleDoubleClick("account_type"); }}
          >
            {isEditingField("account_type") ? (
              <select
                autoFocus
                value={editState.draftValue}
                onChange={(e) => { onUpdateDraft(e.target.value); onFetchImpact(); }}
                onBlur={onFetchImpact}
                className="bg-transparent text-[9px] focus:outline-none"
                onClick={(e) => e.stopPropagation()}
              >
                <option value="BS">BS</option>
                <option value="PL">PL</option>
                <option value="Direct">Direct</option>
                <option value="Indirect">Indirect</option>
                <option value="Capex">Capex</option>
              </select>
            ) : (
              node.account_type
            )}
          </span>
        )}

        {/* Children count */}
        {hasChildren && (
          <span className="text-[10px] text-text-muted shrink-0">{node.children.length}</span>
        )}

        {/* Sync status */}
        <span
          className={cn("w-1.5 h-1.5 rounded-full shrink-0",
            node.sync_status === "synced" ? "bg-success" :
            node.sync_status === "stale" ? "bg-warning" : "bg-danger",
          )}
          title={`Sync: ${node.sync_status}`}
        />

        {/* Edit + Save/Cancel actions (show when this node is being edited) */}
        {isEditing && editState.draftValue !== editState.currentValue && (
          <div className="flex items-center gap-1 shrink-0" onClick={(e) => e.stopPropagation()}>
            <button
              onClick={onSaveEdit}
              disabled={isSaving}
              className="px-2 py-0.5 text-[10px] rounded bg-success/20 text-success hover:bg-success/30 disabled:opacity-50"
            >
              {isSaving ? "..." : "Save"}
            </button>
            <button
              onClick={onCancelEdit}
              className="px-2 py-0.5 text-[10px] rounded bg-surface-secondary text-text-muted hover:text-text-primary"
            >
              Cancel
            </button>
          </div>
        )}

        {/* Hover: edit icon when not currently editing */}
        {!isEditing && (
          <button
            className="p-1 rounded text-text-muted hover:text-primary opacity-0 group-hover:opacity-100 transition-opacity shrink-0"
            title="Double-click to edit fields"
            onClick={(e) => { e.stopPropagation(); handleDoubleClick("description"); }}
          >
            <EditIcon className="w-3 h-3" />
          </button>
        )}
      </div>

      {/* Children */}
      {hasChildren && isExpanded && (
        <div>
          {node.children.map((child) => (
            <AccountTreeRow
              key={child.id}
              node={child}
              depth={depth + 1}
              expanded={expanded}
              selectedId={selectedId}
              editState={editState}
              onToggle={onToggle}
              onSelect={onSelect}
              onStartEdit={onStartEdit}
              onUpdateDraft={onUpdateDraft}
              onFetchImpact={onFetchImpact}
              onSaveEdit={onSaveEdit}
              onCancelEdit={onCancelEdit}
              searchQuery={searchQuery}
              isSaving={isSaving}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/* ── Inline Input ── */
function InlineInput({
  value, onChange, onBlur, onEnter, onEscape, className,
}: {
  value: string;
  onChange: (v: string) => void;
  onBlur: () => void;
  onEnter: () => void;
  onEscape: () => void;
  className?: string;
}) {
  return (
    <input
      autoFocus
      value={value}
      onChange={(e) => onChange(e.target.value)}
      onBlur={onBlur}
      onKeyDown={(e) => {
        e.stopPropagation();
        if (e.key === "Enter") onEnter();
        if (e.key === "Escape") onEscape();
      }}
      onClick={(e) => e.stopPropagation()}
      className={cn(
        "bg-surface border border-primary rounded px-1.5 py-0.5 text-text-primary focus:outline-none",
        className,
      )}
    />
  );
}

/* ── Impact Panel ── */
function ImpactPanel({
  impact, isLoading, editState, onClose, onSave, onCancel, isSaving,
}: {
  impact: any;
  isLoading: boolean;
  editState: any;
  onClose: () => void;
  onSave: () => void;
  onCancel: () => void;
  isSaving: boolean;
}) {
  return (
    <div className="fixed bottom-0 left-[260px] right-0 z-40 animate-fade-in">
      <div className="glass-card border-t-2 border-primary/40 rounded-b-none">
        {/* Header */}
        <div className="px-6 py-3 border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="text-sm font-semibold text-text-primary">
              Mapping Impact Preview
            </span>
            {isLoading && (
              <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
            )}
            {impact && !isLoading && (
              <span className={cn(
                "px-2 py-0.5 rounded-full text-[10px] font-semibold",
                impact.affected_count > 0
                  ? "bg-warning/15 text-warning"
                  : "bg-success/15 text-success",
              )}>
                {impact.affected_count > 0
                  ? `${impact.affected_count} mapping${impact.affected_count > 1 ? "s" : ""} affected`
                  : "No mappings affected"}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {impact && impact.affected_count > 0 && (
              <>
                <button
                  onClick={onSave}
                  disabled={isSaving}
                  className="px-3 py-1.5 text-xs rounded-lg bg-warning/20 text-warning hover:bg-warning/30 transition-colors disabled:opacity-50"
                >
                  {isSaving ? "Saving..." : "Save Anyway"}
                </button>
                <button
                  onClick={onCancel}
                  className="px-3 py-1.5 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors"
                >
                  Discard Change
                </button>
              </>
            )}
            {impact && impact.affected_count === 0 && (
              <button
                onClick={onSave}
                disabled={isSaving}
                className="px-3 py-1.5 text-xs rounded-lg bg-success/20 text-success hover:bg-success/30 transition-colors disabled:opacity-50"
              >
                {isSaving ? "Saving..." : "Save"}
              </button>
            )}
            <button onClick={onClose} className="text-text-muted hover:text-text-primary p-1">
              <XIcon className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Change summary */}
        {editState && (
          <div className="px-6 py-2 border-b border-border/50 bg-surface-secondary/30 flex items-center gap-3 text-xs">
            <span className="text-text-muted">Proposed change to</span>
            <span className="font-mono text-primary">{editState.accountCode}</span>
            <span className="text-text-muted">{editState.field}:</span>
            <span className="line-through text-danger/80">{editState.currentValue || "(empty)"}</span>
            <span className="text-text-muted">→</span>
            <span className="text-success font-medium">{editState.draftValue || "(empty)"}</span>
          </div>
        )}

        {/* Impact list */}
        {impact && impact.impacts.length > 0 && (
          <div className="max-h-40 overflow-y-auto divide-y divide-border/30 px-6 py-2">
            {impact.impacts.map((item: ImpactItem, i: number) => (
              <div key={i} className="py-2 flex items-center gap-4 text-xs">
                <span className={cn(
                  "px-1.5 py-0.5 rounded text-[9px] font-semibold shrink-0",
                  item.role === "source" ? "bg-success/15 text-success" : "bg-danger/15 text-danger",
                )}>
                  {item.role.toUpperCase()}
                </span>
                <span className="text-text-muted shrink-0 truncate max-w-[200px]">
                  {item.session_name}
                </span>
                {item.domain && (
                  <span className="text-[9px] px-1.5 py-0.5 rounded-full bg-primary/10 text-primary shrink-0">
                    {item.domain}
                  </span>
                )}
                <span className="text-text-secondary truncate">
                  {item.source?.account_code} → {item.target?.account_code}
                </span>
                <span className={cn(
                  "shrink-0 text-[10px] font-semibold",
                  item.current_confidence >= 0.85 ? "text-success" :
                  item.current_confidence >= 0.7 ? "text-warning" : "text-danger",
                )}>
                  {(item.current_confidence * 100).toFixed(0)}%
                </span>
                {item.will_become_stale && (
                  <span className="text-[9px] px-1 py-0.5 rounded bg-warning/15 text-warning shrink-0">⚠ stale</span>
                )}
              </div>
            ))}
          </div>
        )}

        {isLoading && (
          <div className="px-6 py-4 text-xs text-text-muted flex items-center gap-2">
            <div className="w-3.5 h-3.5 border-2 border-primary border-t-transparent rounded-full animate-spin" />
            Analysing mapping impact...
          </div>
        )}
      </div>
    </div>
  );
}

/* ── Icons ── */
function TreeIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>;
}
function ChevronIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round"><polyline points="9 18 15 12 9 6"/></svg>;
}
function SearchIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>;
}
function EditIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>;
}
function XIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>;
}
