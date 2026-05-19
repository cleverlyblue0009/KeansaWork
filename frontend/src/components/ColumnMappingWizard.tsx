"use client";

import React, { useState, useEffect } from "react";
import { cn } from "@/lib/utils";
import type { SchemaInfo, ColumnInfo } from "@/types";

interface ColumnMapping {
  account_code: string | null;
  description: string | null;
  account_type: string | null;
  parent_code: string | null;
}

interface Props {
  schema: SchemaInfo;
  initialMapping?: ColumnMapping;
  onConfirm: (mapping: ColumnMapping) => void;
  onClose: () => void;
}

const STANDARD_FIELDS = [
  { key: "account_code" as const, label: "Account Code", required: true, hint: "Unique identifier for the account (e.g. 1100, GL001)" },
  { key: "description" as const, label: "Description", required: true, hint: "Human-readable name or description of the account" },
  { key: "account_type" as const, label: "Account Type", required: false, hint: "Balance Sheet (BS) or Profit & Loss (PL)" },
  { key: "parent_code" as const, label: "Parent Code", required: false, hint: "Parent account code for hierarchy (optional)" },
];

export function ColumnMappingWizard({ schema, initialMapping, onConfirm, onClose }: Props) {
  const [mapping, setMapping] = useState<ColumnMapping>({
    account_code: null,
    description: null,
    account_type: null,
    parent_code: null,
    ...initialMapping,
  });
  const [step, setStep] = useState(0);
  const [previewRows, setPreviewRows] = useState<Record<string, string>[]>([]);

  const columns = schema.columns;
  const columnNames = columns.map((c) => c.name);

  // Auto-detect mappings from column names
  useEffect(() => {
    const lower = (s: string) => s.toLowerCase().trim();
    const detected: ColumnMapping = { account_code: null, description: null, account_type: null, parent_code: null };

    for (const col of columnNames) {
      const l = lower(col);
      if (!detected.account_code && /account.?code|acct.?code|gl.?account|account.?no|acct$|^code$/.test(l)) {
        detected.account_code = col;
      } else if (!detected.description && /description|desc|account.?name|name|account.?desc/.test(l)) {
        detected.description = col;
      } else if (!detected.account_type && /account.?type|acct.?type|type|bs.?pl|category|statement/.test(l)) {
        detected.account_type = col;
      } else if (!detected.parent_code && /parent.?code|parent|group.?code|group/.test(l)) {
        detected.parent_code = col;
      }
    }
    setMapping((prev) => ({ ...detected, ...Object.fromEntries(Object.entries(prev).filter(([, v]) => v !== null)) }));
  }, []);

  // Build preview from sample values
  useEffect(() => {
    const maxRows = Math.max(...columns.map((c) => c.sample_values.length), 0);
    const rows: Record<string, string>[] = [];
    for (let i = 0; i < Math.min(maxRows, 3); i++) {
      const row: Record<string, string> = {};
      for (const col of columns) {
        row[col.name] = col.sample_values[i] ?? "";
      }
      rows.push(row);
    }
    setPreviewRows(rows);
  }, [columns]);

  const isValid = !!mapping.account_code && !!mapping.description;

  const getMappedField = (field: keyof ColumnMapping) => mapping[field];

  const setField = (field: keyof ColumnMapping, value: string | null) => {
    setMapping((prev) => ({ ...prev, [field]: value === "" ? null : value }));
  };

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div
        className="glass-card w-full max-w-2xl max-h-[90vh] overflow-hidden flex flex-col"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 py-4 border-b border-border flex items-center justify-between shrink-0">
          <div>
            <h2 className="text-sm font-semibold text-text-primary">Column Mapping Wizard</h2>
            <p className="text-xs text-text-muted mt-0.5">
              Map your file columns to standard account fields
            </p>
          </div>
          <button onClick={onClose} className="text-text-muted hover:text-text-primary transition-colors text-lg">✕</button>
        </div>

        {/* Steps */}
        <div className="px-6 pt-4 shrink-0">
          <div className="flex items-center gap-2">
            {["Map Columns", "Preview", "Confirm"].map((s, i) => (
              <React.Fragment key={s}>
                <div className={cn(
                  "flex items-center gap-2 text-xs transition-colors",
                  step === i ? "text-primary font-medium" : step > i ? "text-success" : "text-text-muted"
                )}>
                  <span className={cn(
                    "w-5 h-5 rounded-full flex items-center justify-center text-[10px] font-bold",
                    step === i ? "bg-primary text-white" : step > i ? "bg-success text-white" : "bg-surface-secondary text-text-muted"
                  )}>
                    {step > i ? "✓" : i + 1}
                  </span>
                  {s}
                </div>
                {i < 2 && <div className="flex-1 h-px bg-border" />}
              </React.Fragment>
            ))}
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 overflow-y-auto p-6">
          {step === 0 && (
            <div className="space-y-4">
              <p className="text-xs text-text-muted">
                Detected <strong className="text-text-secondary">{columns.length} columns</strong> from your file.
                Auto-detection has pre-filled likely matches — review and adjust below.
              </p>
              {STANDARD_FIELDS.map((field) => (
                <div key={field.key} className="space-y-1.5">
                  <div className="flex items-center gap-2">
                    <label className="text-sm font-medium text-text-primary">{field.label}</label>
                    {field.required && (
                      <span className="text-[10px] text-danger font-semibold">REQUIRED</span>
                    )}
                  </div>
                  <p className="text-xs text-text-muted">{field.hint}</p>
                  <select
                    value={getMappedField(field.key) ?? ""}
                    onChange={(e) => setField(field.key, e.target.value)}
                    className="w-full bg-surface-secondary border border-border rounded-lg px-3 py-2 text-sm text-text-primary focus:outline-none focus:border-primary"
                  >
                    <option value="">— Not mapped —</option>
                    {columnNames.map((col) => (
                      <option key={col} value={col}>{col}</option>
                    ))}
                  </select>
                  {getMappedField(field.key) && (
                    <div className="flex gap-2 flex-wrap">
                      {columns
                        .find((c) => c.name === getMappedField(field.key))
                        ?.sample_values.slice(0, 3)
                        .map((v, i) => (
                          <span key={i} className="px-2 py-0.5 rounded bg-surface-secondary text-xs text-text-secondary font-mono">
                            {v || "(empty)"}
                          </span>
                        ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {step === 1 && (
            <div className="space-y-4">
              <p className="text-xs text-text-muted">Preview of how your data will be interpreted:</p>
              <div className="overflow-x-auto">
                <table className="w-full text-xs border-collapse">
                  <thead>
                    <tr className="border-b border-border">
                      {STANDARD_FIELDS.filter((f) => mapping[f.key]).map((f) => (
                        <th key={f.key} className="px-3 py-2 text-left text-text-muted font-semibold uppercase tracking-wider">
                          {f.label}
                          <span className="ml-1 text-text-muted/60 normal-case font-normal">← {mapping[f.key]}</span>
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {previewRows.map((row, i) => (
                      <tr key={i} className="border-b border-border/30 hover:bg-surface-secondary/30">
                        {STANDARD_FIELDS.filter((f) => mapping[f.key]).map((f) => (
                          <td key={f.key} className={cn(
                            "px-3 py-2",
                            f.key === "account_code" ? "font-mono text-primary" : "text-text-secondary"
                          )}>
                            {row[mapping[f.key]!] || <span className="text-text-muted italic">(empty)</span>}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {!isValid && (
                <div className="bg-danger/10 border border-danger/20 rounded-lg px-4 py-3 text-sm text-danger">
                  Account Code and Description are required before proceeding.
                </div>
              )}
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <p className="text-xs text-text-muted">Confirm your column mapping configuration:</p>
              <div className="space-y-2">
                {STANDARD_FIELDS.map((f) => (
                  <div key={f.key} className="flex items-center justify-between py-2 border-b border-border/30">
                    <span className="text-sm text-text-secondary">{f.label}</span>
                    {mapping[f.key] ? (
                      <span className="font-mono text-xs text-primary bg-primary/10 px-2 py-0.5 rounded">{mapping[f.key]}</span>
                    ) : (
                      <span className="text-xs text-text-muted italic">Not mapped</span>
                    )}
                  </div>
                ))}
              </div>
              <div className="bg-primary/5 border border-primary/20 rounded-lg px-4 py-3 text-sm text-text-secondary">
                Clicking <strong className="text-text-primary">Apply Mapping</strong> will re-process the file using these column assignments.
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="px-6 py-4 border-t border-border flex items-center justify-between shrink-0">
          <button
            onClick={step === 0 ? onClose : () => setStep((s) => s - 1)}
            className="px-4 py-2 text-sm rounded-lg bg-surface-secondary text-text-secondary hover:text-text-primary transition-colors"
          >
            {step === 0 ? "Cancel" : "← Back"}
          </button>
          <button
            onClick={() => {
              if (step < 2) setStep((s) => s + 1);
              else onConfirm(mapping);
            }}
            disabled={step >= 1 && !isValid}
            className="px-4 py-2 text-sm rounded-lg bg-primary text-white hover:bg-primary/90 transition-colors disabled:opacity-40"
          >
            {step === 2 ? "Apply Mapping" : "Next →"}
          </button>
        </div>
      </div>
    </div>
  );
}
