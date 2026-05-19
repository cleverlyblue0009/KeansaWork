"use client";

import { useEffect, useRef } from "react";
import { connectSocket, disconnectSocket } from "@/lib/socket";
import { useCOAStore } from "@/stores/coaStore";
import { useMappingStore } from "@/stores/mappingStore";
import { useNotificationStore } from "@/stores/notificationStore";
import { mappingsApi } from "@/lib/api";
import { navigate } from "@/lib/navigation";

export function SocketProvider({ workspaceId = "default" }: { workspaceId?: string }) {
  const initialized = useRef(false);

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;

    const socket = connectSocket(workspaceId);
    const notify = useNotificationStore.getState().addNotification;

    // ── File events ──────────────────────────────────────────────────

    socket.on("file:uploaded", () => {
      useCOAStore.getState().fetchFiles();
    });

    socket.on("file:ready", (data: any) => {
      useCOAStore.getState().fetchFiles();
      notify({
        type: "success",
        title: "File ready",
        message: `${data.filename || "A file"} finished processing and is ready to use.`,
        href: "/chart-of-accounts",
      });
    });

    socket.on("file:processing", (data: any) => {
      useCOAStore.setState((state) => ({
        files: state.files.map((f) =>
          f.id === data.file_id ? { ...f, status: "processing" as const } : f
        ),
      }));
    });

    // ── Account events ───────────────────────────────────────────────

    socket.on("account:changed", (data: any) => {
      // Refresh the COA grid without a page reload
      useCOAStore.setState((state) => ({
        accounts: state.accounts.map((a) =>
          a.id === data.account_id
            ? { ...a, [data.field_name]: data.new_value, sync_status: "stale" as const }
            : a
        ),
      }));

      // Mark related mappings stale in the mapping store
      if (data.account_id) {
        useMappingStore.getState().markMappingsStale(data.account_id);
      }

      const affectedSessions: Array<{ session_id: string; session_name: string }> =
        data.affected_sessions || [];
      const affectedCount: number = data.affected_mappings || 0;

      if (affectedCount === 0) {
        // Simple informational notification — no stale mappings
        notify({
          type: "info",
          title: "Account updated",
          message: `${data.account_code || "Account"}: ${data.field_name} changed to "${data.new_value}".`,
          href: "/chart-of-accounts",
        });
        return;
      }

      // Build one notification per affected session with Remap buttons
      affectedSessions.forEach((s) => {
        const sessionUrl = `/account-mapping?session_id=${s.session_id}`;

        notify({
          type: "warning",
          title: `${affectedCount} mapping${affectedCount !== 1 ? "s" : ""} turned stale`,
          message: `Editing "${data.account_code}" (${data.field_name} → "${data.new_value}") invalidated ${affectedCount} mapping${affectedCount !== 1 ? "s" : ""} in "${s.session_name}". Notification stays — choose either option.`,
          sessionId: s.session_id,
          sessionUrl,
          actions: [
            {
              label: "🤖 Remap with AI",
              variant: "primary",
              onClick: () => {
                mappingsApi.runAIMapping(s.session_id, true).catch(() => {});
                navigate(sessionUrl);
              },
            },
            {
              label: "✏️ Review Manually",
              variant: "secondary",
              onClick: () => navigate(sessionUrl),
            },
          ],
        });
      });

      // Fallback: no session context but there are stale mappings
      if (affectedSessions.length === 0 && affectedCount > 0) {
        notify({
          type: "warning",
          title: `${affectedCount} mapping${affectedCount !== 1 ? "s" : ""} turned stale`,
          message: `Editing "${data.account_code}" affected ${affectedCount} mapping${affectedCount !== 1 ? "s" : ""}. Go to Account Matching to remap them.`,
          actions: [
            {
              label: "Go to Mappings",
              variant: "primary",
              onClick: () => { navigate("/account-mapping"); },
            },
          ],
        });
      }
    });

    socket.on("account:deleted", (data: any) => {
      const affectedSessions: Array<{ session_id: string; session_name: string }> =
        data.affected_sessions || [];

      // Refresh file list
      useCOAStore.getState().fetchFiles();

      if (affectedSessions.length > 0) {
        affectedSessions.forEach((s) => {
          const sessionUrl = `/account-mapping?session_id=${s.session_id}`;
          notify({
            type: "warning",
            title: "Account deleted — mappings affected",
            message: `Account "${data.account_code || ""}" was deleted. Mappings in "${s.session_name}" may be broken. Notification stays — choose either option.`,
            sessionId: s.session_id,
            sessionUrl,
            actions: [
              {
                label: "🤖 Remap with AI",
                variant: "primary",
                onClick: () => {
                  mappingsApi.runAIMapping(s.session_id, true).catch(() => {});
                  navigate(sessionUrl);
                },
              },
              {
                label: "✏️ Review Manually",
                variant: "secondary",
                onClick: () => navigate(sessionUrl),
              },
            ],
          });
        });
      } else {
        notify({
          type: "warning",
          title: "Account deleted",
          message: `Account "${data.account_code || ""}" was removed from ${data.filename || "a file"}.`,
          href: "/chart-of-accounts",
        });
      }
    });

    // ── Mapping events ───────────────────────────────────────────────

    socket.on("mapping:stale", (data: any) => {
      if (data.account_id) {
        useMappingStore.getState().markMappingsStale(data.account_id);
      }
    });

    socket.on("mapping:updated", (data: any) => {
      const { currentSession, fetchResults, fetchStats } = useMappingStore.getState();
      if (currentSession && data.session_id === currentSession.id) {
        fetchResults();
        fetchStats();
      }

      const reviewCount = data.review_count ?? 0;
      const sessionName = data.session_name || "Mapping session";
      const total = data.stats?.mapped ?? 0;

      notify({
        type: reviewCount > 0 ? "review" : "success",
        title: reviewCount > 0
          ? `${reviewCount} mapping${reviewCount !== 1 ? "s" : ""} need review`
          : "Mapping complete",
        message: reviewCount > 0
          ? `"${sessionName}" finished. ${reviewCount} account${reviewCount !== 1 ? "s" : ""} need human review.`
          : `"${sessionName}" mapped ${total} accounts successfully.`,
        actions: reviewCount > 0
          ? [
              {
                label: "✏️ Review Now",
                variant: "primary",
                onClick: () => { navigate("/account-mapping"); },
              },
            ]
          : undefined,
      });
    });

    socket.on("mapping:review_updated", (data: any) => {
      const { currentSession, fetchResults, fetchStats } = useMappingStore.getState();
      if (currentSession && data.session_id === currentSession.id) {
        fetchResults();
        fetchStats();
      }

      const verb =
        data.decision === "approved" ? "Approved" :
        data.decision === "rejected" ? "Rejected" :
        "Updated";

      notify({
        type: data.decision === "approved" ? "success" : "info",
        title: `Mapping ${verb}`,
        message: `A mapping decision (${data.decision}) was recorded.`,
      });
    });

    socket.on("mapping:progress", (data: any) => {
      const { currentSession, setMappingProgress } = useMappingStore.getState();
      if (currentSession && data.session_id === currentSession.id) {
        setMappingProgress(data.progress ?? 0, data.message ?? "");
      }
    });

    // LLM enrichment finished in background — silently refresh results
    socket.on("mapping:enriched", (data: any) => {
      const { currentSession, fetchResults, fetchStats } = useMappingStore.getState();
      if (currentSession && data.session_id === currentSession.id) {
        fetchResults();
        fetchStats();
      }
    });

    // Impact analysis after account edit — forward to window for ImpactPanel + notify
    socket.on("mapping:impact", (data: any) => {
      window.dispatchEvent(new CustomEvent("mapping:impact", { detail: data }));

      const affected: number = data.affected ?? 0;
      if (affected === 0) return;

      const critical: number = data.critical ?? 0;
      const degraded: number = data.degraded ?? 0;
      const changeType: string = data.change_type ?? "change";
      const code: string = data.account_code ?? "";

      // Collect unique sessions from impact items for targeted remap actions
      const sessionMap: Map<string, string> = new Map();
      (data.items ?? []).forEach((item: any) => {
        if (item.session_id && item.session_name) {
          sessionMap.set(item.session_id, item.session_name);
        }
      });
      const uniqueSessions = Array.from(sessionMap.entries());

      const type = critical > 0 ? "warning" : degraded > 0 ? "warning" : "info";
      const title = critical > 0
        ? `${critical} critical mapping${critical !== 1 ? "s" : ""} — action needed`
        : degraded > 0
        ? `${degraded} mapping${degraded !== 1 ? "s" : ""} degraded`
        : `${affected} mapping${affected !== 1 ? "s" : ""} re-evaluated`;
      const body = `"${code}" ${changeType === "child_added" ? "got a new child account" : `${changeType} changed`}. ${affected} mapping${affected !== 1 ? "s" : ""} affected — ${critical > 0 ? "critical mappings need remapping." : degraded > 0 ? "some degraded, review recommended." : "all stable."}`;

      if (uniqueSessions.length > 0) {
        uniqueSessions.forEach(([sessionId, sessionName]) => {
          const sessionUrl = `/account-mapping?session_id=${sessionId}`;
          notify({
            type,
            title,
            message: `${body} Session: "${sessionName}". Notification stays — choose an option.`,
            sessionId,
            sessionUrl,
            actions: [
              {
                label: "🤖 Remap with AI",
                variant: "primary" as const,
                onClick: () => {
                  mappingsApi.runAIMapping(sessionId, true).catch(() => {});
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
      } else {
        notify({
          type,
          title,
          message: body,
          actions: [
            {
              label: "View in COA Editor",
              variant: "primary" as const,
              onClick: () => navigate("/chart-of-accounts"),
            },
          ],
        });
      }
    });

    // New account added — brief info notification (remap actions come from mapping:impact)
    socket.on("mapping:new_account_mapped", (data: any) => {
      const sessions: number = data.sessions_mapped ?? 0;
      const code: string = data.account_code ?? "";
      if (sessions === 0) return;
      notify({
        type: "info",
        title: "New account auto-mapped",
        message: `"${code}" was mapped across ${sessions} session${sessions !== 1 ? "s" : ""}. Parent hierarchy impact is being analysed.`,
        href: "/chart-of-accounts",
      });
    });

    // ── System events ────────────────────────────────────────────────

    socket.on("disconnect", () => {
      console.warn("[WS] Disconnected from server");
    });

    socket.on("connect_error", (err: any) => {
      console.warn("[WS] Connection error:", err.message);
    });

    return () => {
      disconnectSocket();
      initialized.current = false;
    };
  }, [workspaceId]);

  return null;
}
