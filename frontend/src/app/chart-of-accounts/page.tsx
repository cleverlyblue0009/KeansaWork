"use client";

import React, { useEffect, useState, useCallback } from "react";
import { useCOAStore } from "@/stores/coaStore";
import { IntegrationModal } from "@/components/IntegrationModal";
import { ColumnMappingWizard } from "@/components/ColumnMappingWizard";
import { AccountTreeView } from "@/components/coa-editor/AccountTreeView";
import { ImpactPanel } from "@/components/coa-editor/ImpactPanel";
import { useCOATree } from "@/hooks/useCOATree";
import { coaApi } from "@/lib/api";
import { navigate } from "@/lib/navigation";
import type { UploadedFile, ImpactReport } from "@/types";
import { formatFileSize, formatDate, cn } from "@/lib/utils";

export default function ChartOfAccountsPage() {
  const {
    files, selectedFile, isLoadingFiles, isUploading,
    fetchFiles, selectFile, uploadFiles, processFile, deleteFile,
  } = useCOAStore();

  const [showIntegrationModal, setShowIntegrationModal] = useState(false);
  const [showColumnWizard, setShowColumnWizard] = useState(false);
  const [wizardFile, setWizardFile] = useState<UploadedFile | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  useEffect(() => { fetchFiles(); }, [fetchFiles]);

  // ── Tree hook (loads when a file is selected) ────────────────────
  const tree = useCOATree(selectedFile?.id ?? null);

  // ── Socket listeners for impact events ───────────────────────────
  useEffect(() => {
    // Listen for mapping:impact events from the backend
    const handler = (data: ImpactReport) => {
      if (selectedFile && data) tree.setImpact(data);
    };
    // SocketProvider already handles this — we just read impactReport from useCOATree
  }, [selectedFile, tree]);

  // Wire socket events via window events (SocketProvider emits these)
  useEffect(() => {
    const onImpact = (e: CustomEvent) => tree.setImpact(e.detail as ImpactReport);
    window.addEventListener("mapping:impact" as any, onImpact);
    return () => window.removeEventListener("mapping:impact" as any, onImpact);
  }, [tree]);

  const handleOpenColumnWizard = (file: UploadedFile) => {
    setWizardFile(file);
    setShowColumnWizard(true);
  };

  const handleColumnMappingConfirm = async () => {
    if (!wizardFile) return;
    setShowColumnWizard(false);
    await processFile(wizardFile.id);
  };

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Modals */}
      {showIntegrationModal && (
        <IntegrationModal
          onClose={() => setShowIntegrationModal(false)}
          onIngested={() => { setShowIntegrationModal(false); fetchFiles(); }}
        />
      )}
      {showColumnWizard && wizardFile?.schema_info && (
        <ColumnMappingWizard
          schema={wizardFile.schema_info}
          onClose={() => setShowColumnWizard(false)}
          onConfirm={handleColumnMappingConfirm}
        />
      )}

      {/* Page Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-text-primary flex items-center gap-3">
            <span className="w-8 h-8 rounded-lg bg-primary/20 flex items-center justify-center">
              <GridIcon className="w-5 h-5 text-primary" />
            </span>
            Chart of Accounts
          </h1>
          <p className="text-sm text-text-secondary mt-1">Hierarchical account tree editor with real-time mapping impact</p>
        </div>
        <div className="flex items-center gap-2">
          <button className="px-3 py-2 text-xs rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors">
            📁 Local
          </button>
          <button
            onClick={() => setShowIntegrationModal(true)}
            className="px-3 py-2 text-xs rounded-lg bg-primary text-white hover:bg-primary/90 transition-colors flex items-center gap-1.5"
          >
            ☁️ Cloud Source
          </button>
        </div>
      </div>

      {/* Upload Zone */}
      <FileUploadZone onUpload={uploadFiles} isUploading={isUploading} />

      {/* File Explorer */}
      <FileExplorer
        files={files}
        selectedFile={selectedFile}
        isLoading={isLoadingFiles}
        onSelect={selectFile}
        onProcess={processFile}
        onDelete={deleteFile}
        onOpenColumnWizard={handleOpenColumnWizard}
      />

      {/* Hierarchical Tree Editor */}
      {selectedFile && selectedFile.status === "ready" && (
        <AccountTreeView
          roots={tree.roots}
          total={tree.total}
          isLoading={tree.isLoading}
          expandedCodes={tree.expandedCodes}
          editingCode={tree.editingCode}
          newAccountDraft={tree.newAccountDraft}
          onToggle={tree.toggleExpand}
          onExpandAll={tree.expandAll}
          onCollapseAll={tree.collapseAll}
          onStartEdit={tree.startEdit}
          onCancelEdit={tree.cancelEdit}
          onSaveEdit={async (code, patch) => {
            await tree.saveEdit(code, patch);
          }}
          onAddChild={tree.startAddChild}
          onCancelAdd={tree.cancelAdd}
          onSaveNewAccount={tree.saveNewAccount}
          onDeleteAccount={tree.deleteAccount}
          getChildrenCount={tree.getChildrenCount}
          onExport={() => coaApi.exportCOA(selectedFile.id)}
          searchQuery={searchQuery}
          onSearch={setSearchQuery}
        />
      )}

      {/* Impact Panel (slide-up) */}
      {tree.impactReport && (
        <ImpactPanel
          report={tree.impactReport}
          onDismiss={tree.dismissImpact}
          onRemap={(sessionId) => navigate(`/account-mapping?session_id=${sessionId}`)}
        />
      )}
    </div>
  );
}

/* ============================================================
   File Upload Zone
   ============================================================ */
function FileUploadZone({ onUpload, isUploading }: { onUpload: (files: File[]) => void; isUploading: boolean }) {
  const [isDragging, setIsDragging] = useState(false);
  const fileInputRef = React.useRef<HTMLInputElement>(null);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const dropped = Array.from(e.dataTransfer.files).filter((f) => /\.(csv|xlsx|xls)$/i.test(f.name));
    if (dropped.length > 0) onUpload(dropped);
  }, [onUpload]);

  return (
    <div
      className={cn("upload-zone p-6 text-center transition-all", isDragging && "drag-active")}
      onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={handleDrop}
    >
      <input ref={fileInputRef} type="file" multiple accept=".csv,.xlsx,.xls" className="hidden"
        onChange={(e) => { const f = Array.from(e.target.files || []); if (f.length) onUpload(f); e.target.value = ""; }} />
      <div className="flex flex-col items-center gap-3">
        <div className="w-12 h-12 rounded-xl bg-primary/10 flex items-center justify-center">
          <UploadIcon className="w-6 h-6 text-primary" />
        </div>
        <div>
          <p className="text-sm font-medium text-text-primary">
            {isUploading ? "Uploading & Processing..." : "Drop files here or click to upload"}
          </p>
          <p className="text-xs text-text-muted mt-1">Supports CSV, XLSX, XLS — Multiple files supported</p>
        </div>
        {!isUploading ? (
          <button onClick={() => fileInputRef.current?.click()}
            className="px-4 py-2 text-xs rounded-lg bg-primary text-white hover:bg-primary-hover transition-colors">
            Choose Files
          </button>
        ) : (
          <div className="flex items-center gap-2">
            <div className="w-4 h-4 border-2 border-primary border-t-transparent rounded-full animate-spin" />
            <span className="text-xs text-primary">Processing files...</span>
          </div>
        )}
      </div>
      <div className="flex items-center justify-center gap-3 mt-4 pt-4 border-t border-border/50">
        {["OneLake", "Microsoft Fabric", "Oracle ERP"].map((name) => (
          <button key={name} className="px-3 py-1.5 text-[11px] rounded-md bg-surface-secondary border border-border text-text-muted hover:text-text-secondary transition-colors">
            🔗 {name}
          </button>
        ))}
      </div>
    </div>
  );
}

/* ============================================================
   File Explorer
   ============================================================ */
function FileExplorer({
  files, selectedFile, isLoading, onSelect, onProcess, onDelete, onOpenColumnWizard,
}: {
  files: UploadedFile[];
  selectedFile: UploadedFile | null;
  isLoading: boolean;
  onSelect: (f: UploadedFile) => void;
  onProcess: (id: string) => void;
  onDelete: (id: string) => void;
  onOpenColumnWizard?: (f: UploadedFile) => void;
}) {
  if (isLoading) return (
    <div className="glass-card p-6"><div className="space-y-3">{[1,2,3].map(i=><div key={i} className="skeleton h-12 w-full"/>)}</div></div>
  );

  return (
    <div className="glass-card overflow-hidden">
      <div className="px-5 py-3 border-b border-border flex items-center justify-between">
        <h2 className="text-sm font-semibold text-text-primary">Uploaded Files</h2>
        <span className="text-xs text-text-muted">{files.length} files</span>
      </div>
      {files.length === 0 ? (
        <div className="p-12 text-center">
          <FileIcon className="w-8 h-8 text-text-muted mx-auto mb-3" />
          <p className="text-sm text-text-muted">No files uploaded yet</p>
        </div>
      ) : (
        <div className="divide-y divide-border/50 max-h-64 overflow-y-auto">
          {files.map((file) => (
            <div key={file.id} onClick={() => file.status === "ready" && onSelect(file)}
              className={cn("px-5 py-3 flex items-center justify-between cursor-pointer transition-colors",
                selectedFile?.id === file.id ? "bg-primary/8" : "hover:bg-surface-secondary/50")}>
              <div className="flex items-center gap-3 min-w-0">
                <div className={cn("w-2 h-2 rounded-full shrink-0",
                  file.status === "ready" ? "bg-success" : file.status === "processing" ? "bg-warning pulse-live" :
                  file.status === "error" ? "bg-danger" : "bg-text-muted")} />
                <div className="min-w-0">
                  <p className="text-sm font-medium text-text-primary truncate">{file.original_filename}</p>
                  <p className="text-[11px] text-text-muted">{file.file_type.toUpperCase()} · {formatFileSize(file.file_size)} · {formatDate(file.created_at)}</p>
                </div>
              </div>
              <div className="flex items-center gap-3 shrink-0">
                <span className={cn("px-2 py-0.5 rounded text-[10px] font-medium uppercase",
                  file.status === "ready" ? "bg-success/15 text-success" :
                  file.status === "processing" ? "bg-warning/15 text-warning" :
                  file.status === "error" ? "bg-danger/15 text-danger" : "bg-surface-secondary text-text-muted")}>
                  {file.status}
                </span>
                {file.status === "ready" && <span className="text-xs text-text-secondary">{file.row_count} rows</span>}
                {file.status === "pending" && (
                  <button onClick={(e) => { e.stopPropagation(); onProcess(file.id); }}
                    className="px-2 py-1 text-[10px] rounded bg-primary/20 text-primary hover:bg-primary/30 transition-colors">
                    Process
                  </button>
                )}
                {file.status === "ready" && onOpenColumnWizard && (
                  <button onClick={(e) => { e.stopPropagation(); onOpenColumnWizard(file); }}
                    className="px-2 py-1 text-[10px] rounded bg-surface-secondary border border-border text-text-muted hover:text-text-primary transition-colors"
                    title="Column Mapping Wizard">
                    🗂 Map
                  </button>
                )}
                <button onClick={(e) => { e.stopPropagation(); onDelete(file.id); }}
                  className="text-text-muted hover:text-danger transition-colors">
                  <TrashIcon className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/* ── Icons ── */
function UploadIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>;
}
function FileIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>;
}
function TrashIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>;
}
function GridIcon(p: React.SVGProps<SVGSVGElement>) {
  return <svg {...p} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/><rect x="3" y="14" width="7" height="7"/></svg>;
}
