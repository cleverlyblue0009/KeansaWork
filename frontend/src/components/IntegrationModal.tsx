"use client";

import React, { useState } from "react";
import { integrationsApi } from "@/lib/api";
import { cn } from "@/lib/utils";

type IntegrationType = "onelake" | "fabric" | "oracle";

interface Props {
  onClose: () => void;
  onIngested: () => void;
}

const INTEGRATION_CONFIGS: Record<IntegrationType, { label: string; fields: { key: string; label: string; type: string; required: boolean; placeholder: string }[] }> = {
  onelake: {
    label: "Azure OneLake",
    fields: [
      { key: "account_name", label: "Storage Account Name", type: "text", required: true, placeholder: "mystorageaccount" },
      { key: "container_name", label: "Container / Filesystem", type: "text", required: true, placeholder: "finance-data" },
      { key: "tenant_id", label: "Tenant ID", type: "text", required: false, placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" },
      { key: "client_id", label: "Client ID (App Registration)", type: "text", required: false, placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" },
      { key: "client_secret", label: "Client Secret", type: "password", required: false, placeholder: "Your client secret" },
    ],
  },
  fabric: {
    label: "Microsoft Fabric",
    fields: [
      { key: "workspace_id", label: "Workspace ID", type: "text", required: true, placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" },
      { key: "dataset_id", label: "Dataset ID", type: "text", required: true, placeholder: "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" },
      { key: "access_token", label: "Access Token", type: "password", required: true, placeholder: "Bearer token from Azure AD" },
    ],
  },
  oracle: {
    label: "Oracle ERP",
    fields: [
      { key: "host", label: "Host / Server", type: "text", required: true, placeholder: "oracle.company.com" },
      { key: "port", label: "Port", type: "text", required: false, placeholder: "1521" },
      { key: "service_name", label: "Service Name / SID", type: "text", required: false, placeholder: "ORCL" },
      { key: "username", label: "Username", type: "text", required: true, placeholder: "GL_USER" },
      { key: "password", label: "Password", type: "password", required: true, placeholder: "••••••••" },
      { key: "rest_url", label: "REST URL (optional)", type: "text", required: false, placeholder: "https://host/ords" },
    ],
  },
};

export function IntegrationModal({ onClose, onIngested }: Props) {
  const [selectedType, setSelectedType] = useState<IntegrationType>("onelake");
  const [config, setConfig] = useState<Record<string, string>>({});
  const [connectionName, setConnectionName] = useState("");
  const [step, setStep] = useState<"configure" | "test" | "select" | "ingest">("configure");
  const [testResult, setTestResult] = useState<{ status: string; message?: string; error?: string; sample_paths?: string[] } | null>(null);
  const [savedConnectionId, setSavedConnectionId] = useState<string | null>(null);
  const [availablePaths, setAvailablePaths] = useState<string[]>([]);
  const [selectedPath, setSelectedPath] = useState("");
  const [isLoading, setIsLoading] = useState(false);

  const currentConfig = INTEGRATION_CONFIGS[selectedType];

  const handleFieldChange = (key: string, value: string) => {
    setConfig((prev) => ({ ...prev, [key]: value }));
  };

  const handleTest = async () => {
    setIsLoading(true);
    setTestResult(null);
    try {
      const result = await integrationsApi.testConnection(selectedType, config);
      setTestResult(result);
    } catch (e: any) {
      setTestResult({ status: "failed", error: e.message });
    } finally {
      setIsLoading(false);
    }
  };

  const handleSaveAndDiscover = async () => {
    setIsLoading(true);
    try {
      const name = connectionName || `${currentConfig.label} Connection`;
      const conn = await integrationsApi.createConnection({
        name,
        integration_type: selectedType,
        config,
      });
      setSavedConnectionId(conn.id);
      const schema = await integrationsApi.discoverSchema(conn.id);
      const paths = (schema.tables || []).map((t: any) => t.name || t);
      setAvailablePaths(paths);
      if (paths.length > 0) setSelectedPath(paths[0]);
      setStep("select");
    } catch (e: any) {
      setTestResult({ status: "failed", error: e.message });
    } finally {
      setIsLoading(false);
    }
  };

  const handleIngest = async () => {
    if (!savedConnectionId || !selectedPath) return;
    setIsLoading(true);
    try {
      await integrationsApi.ingest(savedConnectionId, selectedPath);
      setStep("ingest");
      setTimeout(() => { onIngested(); onClose(); }, 2000);
    } catch (e: any) {
      setTestResult({ status: "failed", error: e.message });
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="fixed inset-0 bg-black/60 z-50 flex items-center justify-center p-4" onClick={onClose}>
      <div className="glass-card w-full max-w-lg" onClick={(e) => e.stopPropagation()}>
        {/* Header */}
        <div className="px-6 py-4 border-b border-border flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-text-primary">Connect External Data Source</h2>
            <p className="text-xs text-text-muted mt-0.5">Import accounts from cloud or ERP systems</p>
          </div>
          <button onClick={onClose} className="text-text-muted hover:text-text-primary text-lg">✕</button>
        </div>

        <div className="p-6 space-y-5">
          {step === "ingest" ? (
            <div className="text-center py-8">
              <div className="w-12 h-12 rounded-full bg-success/20 flex items-center justify-center mx-auto mb-4">
                <span className="text-success text-2xl">✓</span>
              </div>
              <p className="text-sm font-medium text-text-primary">Ingestion Started</p>
              <p className="text-xs text-text-muted mt-1">Your data is being imported in the background. It will appear in the file list shortly.</p>
            </div>
          ) : step === "select" ? (
            <>
              <div>
                <p className="text-xs text-text-muted uppercase tracking-wider font-semibold mb-3">Select Table / File to Import</p>
                {availablePaths.length === 0 ? (
                  <p className="text-sm text-text-muted">No tables or files discovered from this connection.</p>
                ) : (
                  <div className="space-y-1 max-h-48 overflow-y-auto">
                    {availablePaths.map((p) => (
                      <label key={p} className={cn(
                        "flex items-center gap-3 px-3 py-2.5 rounded-lg cursor-pointer transition-colors",
                        selectedPath === p ? "bg-primary/10 text-primary" : "hover:bg-surface-secondary/50 text-text-secondary"
                      )}>
                        <input
                          type="radio"
                          name="path"
                          checked={selectedPath === p}
                          onChange={() => setSelectedPath(p)}
                          className="accent-primary"
                        />
                        <span className="text-sm font-mono truncate">{p}</span>
                      </label>
                    ))}
                  </div>
                )}
              </div>
              <div className="flex gap-3 pt-2">
                <button onClick={() => setStep("configure")}
                  className="px-4 py-2 text-sm rounded-lg bg-surface-secondary text-text-secondary hover:text-text-primary transition-colors">
                  ← Back
                </button>
                <button
                  onClick={handleIngest}
                  disabled={!selectedPath || isLoading}
                  className="flex-1 px-4 py-2 text-sm rounded-lg bg-primary text-white hover:bg-primary/90 transition-colors disabled:opacity-50"
                >
                  {isLoading ? "Starting ingestion..." : `Import "${selectedPath}"`}
                </button>
              </div>
            </>
          ) : (
            <>
              {/* Integration type selector */}
              <div>
                <p className="text-xs text-text-muted uppercase tracking-wider font-semibold mb-3">Integration Type</p>
                <div className="grid grid-cols-3 gap-2">
                  {(Object.keys(INTEGRATION_CONFIGS) as IntegrationType[]).map((type) => (
                    <button
                      key={type}
                      onClick={() => { setSelectedType(type); setConfig({}); setTestResult(null); }}
                      className={cn(
                        "px-3 py-2.5 rounded-lg text-sm text-center transition-colors border",
                        selectedType === type
                          ? "bg-primary/15 border-primary text-primary"
                          : "bg-surface-secondary border-border text-text-secondary hover:text-text-primary"
                      )}
                    >
                      {INTEGRATION_CONFIGS[type].label}
                    </button>
                  ))}
                </div>
              </div>

              {/* Connection name */}
              <div>
                <label className="text-xs text-text-muted uppercase tracking-wider font-semibold block mb-2">Connection Name</label>
                <input
                  value={connectionName}
                  onChange={(e) => setConnectionName(e.target.value)}
                  placeholder={`${currentConfig.label} Connection`}
                  className="w-full bg-surface-secondary border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary"
                />
              </div>

              {/* Dynamic config fields */}
              <div className="space-y-3">
                <p className="text-xs text-text-muted uppercase tracking-wider font-semibold">Connection Settings</p>
                {currentConfig.fields.map((field) => (
                  <div key={field.key}>
                    <label className="text-xs text-text-secondary block mb-1.5">
                      {field.label}
                      {field.required && <span className="text-danger ml-1">*</span>}
                    </label>
                    <input
                      type={field.type}
                      value={config[field.key] || ""}
                      onChange={(e) => handleFieldChange(field.key, e.target.value)}
                      placeholder={field.placeholder}
                      className="w-full bg-surface-secondary border border-border rounded-lg px-3 py-2 text-sm text-text-primary placeholder:text-text-muted focus:outline-none focus:border-primary"
                    />
                  </div>
                ))}
              </div>

              {/* Test result */}
              {testResult && (
                <div className={cn(
                  "rounded-lg px-4 py-3 text-sm",
                  testResult.status === "success" || testResult.status === "simulated"
                    ? "bg-success/10 border border-success/20 text-success"
                    : "bg-danger/10 border border-danger/20 text-danger"
                )}>
                  {testResult.message || testResult.error || testResult.status}
                  {testResult.sample_paths && (
                    <div className="mt-2 space-y-1">
                      {testResult.sample_paths.map((p) => (
                        <p key={p} className="font-mono text-xs opacity-80">{p}</p>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Actions */}
              <div className="flex gap-3 pt-1">
                <button
                  onClick={handleTest}
                  disabled={isLoading}
                  className="px-4 py-2 text-sm rounded-lg bg-surface-secondary border border-border text-text-secondary hover:text-text-primary transition-colors disabled:opacity-50"
                >
                  {isLoading ? "Testing..." : "Test Connection"}
                </button>
                <button
                  onClick={handleSaveAndDiscover}
                  disabled={isLoading}
                  className="flex-1 px-4 py-2 text-sm rounded-lg bg-primary text-white hover:bg-primary/90 transition-colors disabled:opacity-50"
                >
                  {isLoading ? "Connecting..." : "Connect & Browse →"}
                </button>
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
