"use client";

import { useState, useCallback } from "react";
import { coaApi, impactApi } from "@/lib/api";
import type { AccountTreeNode, ImpactAnalysis } from "@/types";

interface EditState {
  accountId: string;
  accountCode: string;
  field: "description" | "account_code" | "account_type";
  currentValue: string;
  draftValue: string;
}

export function useCOAEditor(onAccountUpdated?: (accountId: string) => void) {
  const [selectedNode, setSelectedNode] = useState<AccountTreeNode | null>(null);
  const [editState, setEditState] = useState<EditState | null>(null);
  const [impactData, setImpactData] = useState<ImpactAnalysis | null>(null);
  const [isLoadingImpact, setIsLoadingImpact] = useState(false);
  const [isSaving, setIsSaving] = useState(false);

  const selectNode = useCallback((node: AccountTreeNode | null) => {
    setSelectedNode(node);
    setEditState(null);
    setImpactData(null);
  }, []);

  const startEdit = useCallback(
    async (
      node: AccountTreeNode,
      field: "description" | "account_code" | "account_type",
    ) => {
      const currentValue = String(node[field] ?? "");
      setEditState({
        accountId: node.id,
        accountCode: node.account_code,
        field,
        currentValue,
        draftValue: currentValue,
      });
      setImpactData(null);
    },
    [],
  );

  const updateDraft = useCallback((value: string) => {
    setEditState((prev) => (prev ? { ...prev, draftValue: value } : null));
  }, []);

  const fetchImpact = useCallback(async () => {
    if (!editState || editState.draftValue === editState.currentValue) return;
    setIsLoadingImpact(true);
    try {
      const data = await impactApi.analyze(
        editState.accountId,
        editState.field,
        editState.draftValue,
      );
      setImpactData(data);
    } catch (e) {
      console.error("Impact analysis failed:", e);
    } finally {
      setIsLoadingImpact(false);
    }
  }, [editState]);

  const saveEdit = useCallback(async () => {
    if (!editState || editState.draftValue === editState.currentValue) {
      setEditState(null);
      return;
    }
    setIsSaving(true);
    try {
      await coaApi.updateAccount(editState.accountId, {
        field_name: editState.field,
        old_value: editState.currentValue,
        new_value: editState.draftValue,
      });
      onAccountUpdated?.(editState.accountId);
      setEditState(null);
    } catch (e) {
      console.error("Save failed:", e);
    } finally {
      setIsSaving(false);
    }
  }, [editState, onAccountUpdated]);

  const cancelEdit = useCallback(() => {
    setEditState(null);
    setImpactData(null);
  }, []);

  const closeImpact = useCallback(() => setImpactData(null), []);

  return {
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
  };
}
