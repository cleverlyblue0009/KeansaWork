"use client";

import React, { useState, useCallback } from "react";
import { cn } from "@/lib/utils";
import type { AccountTreeNode } from "@/types";
import { AccountTreeRow, NewAccountRow, DeleteConfirmModal } from "./AccountTreeRow";

interface AccountTreeViewProps {
  roots: AccountTreeNode[];
  total: number;
  isLoading: boolean;
  expandedCodes: Set<string>;
  editingCode: string | null;
  newAccountDraft: { parentCode: string | null; depth: number } | null;
  onToggle: (code: string) => void;
  onExpandAll: () => void;
  onCollapseAll: () => void;
  onStartEdit: (code: string) => void;
  onCancelEdit: () => void;
  onSaveEdit: (code: string, patch: { description?: string; account_type?: string; parent_code?: string }) => void;
  onAddChild: (parentCode: string | null, depth: number) => void;
  onCancelAdd: () => void;
  onSaveNewAccount: (data: { account_code: string; description: string; account_type?: string; parent_code?: string }) => void;
  onDeleteAccount: (code: string, action: "reparent" | "cascade") => void;
  getChildrenCount: (code: string) => Promise<number>;
  onExport: () => void;
  searchQuery: string;
  onSearch: (q: string) => void;
}

export function AccountTreeView({
  roots, total, isLoading, expandedCodes, editingCode, newAccountDraft,
  onToggle, onExpandAll, onCollapseAll,
  onStartEdit, onCancelEdit, onSaveEdit,
  onAddChild, onCancelAdd, onSaveNewAccount,
  onDeleteAccount, getChildrenCount,
  onExport, searchQuery, onSearch,
}: AccountTreeViewProps) {
  const [deleteTarget, setDeleteTarget] = useState<AccountTreeNode | null>(null);
  const [deleteChildrenCount, setDeleteChildrenCount] = useState(0);
  const [addError, setAddError] = useState<string | null>(null);

  const handleDeleteClick = useCallback(async (node: AccountTreeNode) => {
    const count = await getChildrenCount(node.account_code);
    setDeleteChildrenCount(count);
    setDeleteTarget(node);
  }, [getChildrenCount]);

  const handleDeleteConfirm = useCallback((action: "reparent" | "cascade") => {
    if (!deleteTarget) return;
    onDeleteAccount(deleteTarget.account_code, action);
    setDeleteTarget(null);
  }, [deleteTarget, onDeleteAccount]);

  const handleSaveNew = useCallback(async (data: {
    account_code: string; description: string; account_type?: string; parent_code?: string;
  }) => {
    if (!data.account_code.trim()) { setAddError("Account code is required"); return; }
    if (!data.description.trim()) { setAddError("Description is required"); return; }
    setAddError(null);
    try {
      await onSaveNewAccount(data);
    } catch (e: any) {
      setAddError(e.message || "Failed to create account");
    }
  }, [onSaveNewAccount]);

  return (
    <div className="glass-card overflow-hidden">
      {/* Toolbar */}
      <div className="px-5 py-3 border-b border-border flex items-center justify-between flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <h2 className="text-sm font-semibold text-text-primary">Account Tree</h2>
          <span className="text-xs text-text-muted">{total} accounts</span>
          <div className="flex items-center gap-1">
            <button onClick={onExpandAll} className="px-2 py-0.5 text-[10px] rounded bg-surface-secondary text-text-muted hover:text-text-primary transition-colors">
              Expand All
            </button>
            <button onClick={onCollapseAll} className="px-2 py-0.5 text-[10px] rounded bg-surface-secondary text-text-muted hover:text-text-primary transition-colors">
              Collapse All
            </button>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="relative">
            <SearchIcon className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-text-muted" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => onSearch(e.target.value)}
              placeholder="Search accounts..."
              className="bg-surface-secondary border border-border rounded-md pl-8 pr-3 py-1.5 text-xs text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary w-44"
            />
          </div>
          <button
            onClick={() => onAddChild(null, 0)}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-primary/15 text-primary border border-primary/30 hover:bg-primary/25 text-xs font-medium transition-colors"
          >
            <PlusIcon className="w-3.5 h-3.5" /> Add Account
          </button>
          <button
            onClick={onExport}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-surface-secondary border border-border text-text-secondary hover:text-text-primary text-xs transition-colors"
          >
            <DownloadIcon className="w-3.5 h-3.5" /> Export
          </button>
        </div>
      </div>

      {/* Tree table */}
      <div className="overflow-auto max-h-[600px]">
        {isLoading ? (
          <div className="p-8 space-y-2">
            {Array.from({ length: 8 }).map((_, i) => (
              <div key={i} className="skeleton h-9 w-full" style={{ width: `${100 - i * 3}%` }} />
            ))}
          </div>
        ) : roots.length === 0 ? (
          <div className="p-12 text-center text-text-muted text-sm">No accounts yet. Upload a file or add an account.</div>
        ) : (
          <table className="w-full text-left">
            <thead className="sticky top-0 z-10 bg-surface-secondary border-b border-border">
              <tr>
                <th className="w-8 px-3 py-2 text-xs font-medium text-text-muted" />
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-36">Code</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted">Description</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-24">Type</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-24">Status</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-24">Mappings</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-28">Modified</th>
                <th className="px-3 py-2 text-xs font-medium text-text-muted w-28">Actions</th>
              </tr>
            </thead>
            <tbody>
              {/* Root-level add row */}
              {newAccountDraft?.parentCode === null && (
                <NewAccountRow
                  parentCode={null}
                  depth={0}
                  onSave={handleSaveNew}
                  onCancel={onCancelAdd}
                  error={addError}
                />
              )}
              {roots.map((node) => (
                <TreeNodeRows
                  key={node.account_code}
                  node={node}
                  expandedCodes={expandedCodes}
                  editingCode={editingCode}
                  newAccountDraft={newAccountDraft}
                  addError={addError}
                  onToggle={onToggle}
                  onStartEdit={onStartEdit}
                  onCancelEdit={onCancelEdit}
                  onSaveEdit={onSaveEdit}
                  onAddChild={onAddChild}
                  onDeleteClick={handleDeleteClick}
                  onSaveNewAccount={handleSaveNew}
                  onCancelAdd={onCancelAdd}
                  searchQuery={searchQuery}
                />
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Delete modal */}
      {deleteTarget && (
        <DeleteConfirmModal
          node={deleteTarget}
          childrenCount={deleteChildrenCount}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </div>
  );
}


/* ── Recursive node renderer ─────────────────────────────────────── */

function TreeNodeRows({
  node, expandedCodes, editingCode, newAccountDraft, addError,
  onToggle, onStartEdit, onCancelEdit, onSaveEdit,
  onAddChild, onDeleteClick, onSaveNewAccount, onCancelAdd,
  searchQuery,
}: {
  node: AccountTreeNode;
  expandedCodes: Set<string>;
  editingCode: string | null;
  newAccountDraft: { parentCode: string | null; depth: number } | null;
  addError: string | null;
  onToggle: (code: string) => void;
  onStartEdit: (code: string) => void;
  onCancelEdit: () => void;
  onSaveEdit: (code: string, patch: any) => void;
  onAddChild: (parentCode: string | null, depth: number) => void;
  onDeleteClick: (node: AccountTreeNode) => void;
  onSaveNewAccount: (data: any) => void;
  onCancelAdd: () => void;
  searchQuery: string;
}) {
  const isExpanded = expandedCodes.has(node.account_code);
  const depth = node.depth ?? node.hierarchy_level ?? 0;

  // Filter by search
  const matchesSearch = !searchQuery ||
    node.account_code.toLowerCase().includes(searchQuery.toLowerCase()) ||
    node.description.toLowerCase().includes(searchQuery.toLowerCase());

  if (!matchesSearch && !searchQuery) return null;
  if (!matchesSearch && searchQuery) {
    // Still show if a descendant matches
    const hasMatchingChild = (n: AccountTreeNode): boolean =>
      n.description.toLowerCase().includes(searchQuery.toLowerCase()) ||
      n.account_code.toLowerCase().includes(searchQuery.toLowerCase()) ||
      (n.children || []).some(hasMatchingChild);
    if (!(node.children || []).some(hasMatchingChild)) return null;
  }

  return (
    <>
      <AccountTreeRow
        node={node}
        isExpanded={isExpanded}
        isEditing={editingCode === node.account_code}
        onToggle={() => onToggle(node.account_code)}
        onStartEdit={() => onStartEdit(node.account_code)}
        onCancelEdit={onCancelEdit}
        onSaveEdit={(patch) => onSaveEdit(node.account_code, patch)}
        onAddChild={() => onAddChild(node.account_code, depth + 1)}
        onDelete={() => onDeleteClick(node)}
      />

      {/* Inline add-child row */}
      {newAccountDraft?.parentCode === node.account_code && (
        <NewAccountRow
          parentCode={node.account_code}
          depth={depth + 1}
          parentType={node.account_type || undefined}
          onSave={onSaveNewAccount}
          onCancel={onCancelAdd}
          error={addError}
        />
      )}

      {/* Children (rendered only when expanded) */}
      {isExpanded && (node.children || []).map((child) => (
        <TreeNodeRows
          key={child.account_code}
          node={child}
          expandedCodes={expandedCodes}
          editingCode={editingCode}
          newAccountDraft={newAccountDraft}
          addError={addError}
          onToggle={onToggle}
          onStartEdit={onStartEdit}
          onCancelEdit={onCancelEdit}
          onSaveEdit={onSaveEdit}
          onAddChild={onAddChild}
          onDeleteClick={onDeleteClick}
          onSaveNewAccount={onSaveNewAccount}
          onCancelAdd={onCancelAdd}
          searchQuery={searchQuery}
        />
      ))}
    </>
  );
}

function SearchIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></svg>;
}
function PlusIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><line x1="12" y1="5" x2="12" y2="19" /><line x1="5" y1="12" x2="19" y2="12" /></svg>;
}
function DownloadIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" /></svg>;
}
