"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { coaApi } from "@/lib/api";
import type { AccountTreeNode, COATreeResponse, ImpactReport } from "@/types";
import { useNotificationStore } from "@/stores/notificationStore";
import { mappingsApi } from "@/lib/api";
import { navigate } from "@/lib/navigation";

interface NewAccountDraft {
  parentCode: string | null;  // null = root
  depth: number;
}

export function useCOATree(fileId: string | null) {
  const [roots, setRoots] = useState<AccountTreeNode[]>([]);
  const [total, setTotal] = useState(0);
  const [maxDepth, setMaxDepth] = useState(0);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Expand/collapse state — Set of account_codes that are expanded
  const [expandedCodes, setExpandedCodes] = useState<Set<string>>(new Set());

  // Inline editing state
  const [editingCode, setEditingCode] = useState<string | null>(null);

  // New account draft (inline add form)
  const [newAccountDraft, setNewAccountDraft] = useState<NewAccountDraft | null>(null);

  // Impact panel
  const [impactReport, setImpactReport] = useState<ImpactReport | null>(null);

  const fileIdRef = useRef(fileId);
  fileIdRef.current = fileId;

  const notify = useNotificationStore.getState().addNotification;

  // Poll stale-summary after any mutating operation and surface as notification
  const checkStaleAndNotify = useCallback(async () => {
    if (!fileIdRef.current) return;
    try {
      const summary = await coaApi.getStaleSummary(fileIdRef.current);
      if (!summary.remap_available) return;
      summary.affected_sessions.forEach((s) => {
        const sessionUrl = `/account-mapping?session_id=${s.session_id}`;
        notify({
          type: summary.has_conflicts ? "warning" : "warning",
          title: `${s.stale_mapping_count} mapping${s.stale_mapping_count !== 1 ? "s" : ""} need remapping`,
          message: `Account change affected ${s.stale_mapping_count} mapping${s.stale_mapping_count !== 1 ? "s" : ""} in "${s.session_name}". Choose an option below.`,
          sessionId: s.session_id,
          sessionUrl,
          actions: [
            {
              label: "🤖 Remap with AI",
              variant: "primary" as const,
              onClick: () => {
                mappingsApi.runAIMapping(s.session_id, true).catch(() => {});
                navigate(sessionUrl);
              },
            },
            {
              label: "✏️ Review Manually",
              variant: "secondary" as const,
              onClick: () => navigate(sessionUrl),
            },
          ],
        });
      });
      if (summary.affected_sessions.length === 0 && summary.stale_count > 0) {
        notify({
          type: "warning",
          title: `${summary.stale_count} mapping${summary.stale_count !== 1 ? "s" : ""} turned stale`,
          message: "An account change invalidated existing mappings. Go to Account Mapping to remap.",
          actions: [
            { label: "Go to Mappings", variant: "primary" as const, onClick: () => navigate("/account-mapping") },
          ],
        });
      }
    } catch {
      // ignore — WebSocket notification is the primary path
    }
  }, [notify]);

  const fetchTree = useCallback(async () => {
    if (!fileId) return;
    setIsLoading(true);
    setError(null);
    try {
      const data: COATreeResponse = await coaApi.getTree(fileId);
      setRoots(data.accounts || []);
      setTotal(data.total || 0);
      setMaxDepth(data.max_depth || 0);
      // Auto-expand all root nodes
      const rootCodes = new Set((data.accounts || []).map((n) => n.account_code));
      setExpandedCodes((prev) => new Set([...prev, ...rootCodes]));
    } catch (e: any) {
      setError(e.message || "Failed to load tree");
    } finally {
      setIsLoading(false);
    }
  }, [fileId]);

  useEffect(() => {
    fetchTree();
  }, [fetchTree]);

  // ── Expand / Collapse ────────────────────────────────────────────

  const toggleExpand = useCallback((code: string) => {
    setExpandedCodes((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  }, []);

  const expandAll = useCallback(() => {
    const codes = new Set<string>();
    function collect(nodes: AccountTreeNode[]) {
      for (const n of nodes) {
        if (n.child_count > 0) codes.add(n.account_code);
        collect(n.children || []);
      }
    }
    collect(roots);
    setExpandedCodes(codes);
  }, [roots]);

  const collapseAll = useCallback(() => {
    setExpandedCodes(new Set());
  }, []);

  // ── Inline edit ──────────────────────────────────────────────────

  const startEdit = useCallback((code: string) => {
    setEditingCode(code);
    setNewAccountDraft(null);
  }, []);

  const cancelEdit = useCallback(() => {
    setEditingCode(null);
  }, []);

  const saveEdit = useCallback(async (
    code: string,
    patch: { description?: string; account_type?: string; parent_code?: string }
  ) => {
    if (!fileIdRef.current) return;
    await coaApi.patchAccount(fileIdRef.current, code, patch);
    setEditingCode(null);
    await fetchTree();
    // Poll stale-summary after background impact runs (~3 s delay)
    setTimeout(() => checkStaleAndNotify(), 3000);
  }, [fetchTree, checkStaleAndNotify]);

  // ── Add child ────────────────────────────────────────────────────

  const startAddChild = useCallback((parentCode: string | null, depth: number) => {
    setNewAccountDraft({ parentCode, depth });
    setEditingCode(null);
    // Expand parent so new row is visible
    if (parentCode) {
      setExpandedCodes((prev) => new Set([...prev, parentCode]));
    }
  }, []);

  const cancelAdd = useCallback(() => {
    setNewAccountDraft(null);
  }, []);

  const saveNewAccount = useCallback(async (data: {
    account_code: string;
    description: string;
    account_type?: string;
    parent_code?: string;
  }) => {
    if (!fileIdRef.current) return;
    const created = await coaApi.createAccount(fileIdRef.current, data);
    setNewAccountDraft(null);
    await fetchTree();
    // Poll stale-summary after background impact + parent re-eval runs (~4 s delay)
    setTimeout(() => checkStaleAndNotify(), 4000);
    return created;
  }, [fetchTree, checkStaleAndNotify]);

  // ── Delete ───────────────────────────────────────────────────────

  const deleteAccount = useCallback(async (
    code: string,
    childrenAction: "reparent" | "cascade" = "reparent"
  ) => {
    if (!fileIdRef.current) return;
    await coaApi.deleteAccount(fileIdRef.current, code, childrenAction);
    setEditingCode(null);
    await fetchTree();
    setTimeout(() => checkStaleAndNotify(), 3000);
  }, [fetchTree, checkStaleAndNotify]);

  // ── Get children count (for delete confirmation) ─────────────────

  const getChildrenCount = useCallback(async (code: string): Promise<number> => {
    if (!fileIdRef.current) return 0;
    const data = await coaApi.getChildren(fileIdRef.current, code);
    return data.count || 0;
  }, []);

  // ── Impact report (from WebSocket) ──────────────────────────────

  const setImpact = useCallback((report: ImpactReport) => {
    setImpactReport(report);
    // Re-fetch tree to reflect confidence/sync changes
    fetchTree();
  }, [fetchTree]);

  const dismissImpact = useCallback(() => {
    setImpactReport(null);
  }, []);

  return {
    roots, total, maxDepth, isLoading, error,
    expandedCodes, toggleExpand, expandAll, collapseAll,
    editingCode, startEdit, cancelEdit, saveEdit,
    newAccountDraft, startAddChild, cancelAdd, saveNewAccount,
    deleteAccount, getChildrenCount,
    impactReport, setImpact, dismissImpact,
    refetch: fetchTree,
  };
}
