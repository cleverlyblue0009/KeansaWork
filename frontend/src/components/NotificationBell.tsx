"use client";

import { useState, useRef, useEffect } from "react";
import { useNotificationStore, type AppNotification, type NotificationAction } from "@/stores/notificationStore";
import { cn } from "@/lib/utils";
import { mappingsApi } from "@/lib/api";
import { navigate } from "@/lib/navigation";

/** Reconstruct action buttons after rehydration from localStorage (actions are stripped on persist). */
function buildActions(n: AppNotification): NotificationAction[] {
  if (n.actions && n.actions.length > 0) return n.actions;
  if (!n.sessionId) return [];
  const url = n.sessionUrl || `/account-mapping?session_id=${n.sessionId}`;
  return [
    {
      label: "🤖 Remap with AI",
      variant: "primary",
      onClick: () => {
        mappingsApi.runAIMapping(n.sessionId!, true).catch(() => {});
        navigate(url);
      },
    },
    {
      label: "✏️ Review Manually",
      variant: "secondary",
      onClick: () => navigate(url),
    },
  ];
}

export function NotificationBell() {
  const [open, setOpen] = useState(false);
  const [mounted, setMounted] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  const { notifications, markAllRead, dismiss, clearAll, unreadCount, markRead } =
    useNotificationStore();

  useEffect(() => { setMounted(true); }, []);

  // Suppress count until after hydration — localStorage rehydration causes mismatch otherwise
  const count = mounted ? unreadCount() : 0;

  useEffect(() => {
    function handler(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  const dotColor: Record<AppNotification["type"], string> = {
    info: "bg-primary",
    success: "bg-success",
    warning: "bg-warning",
    review: "bg-warning",
  };

  const titleColor: Record<AppNotification["type"], string> = {
    info: "text-primary",
    success: "text-success",
    warning: "text-warning",
    review: "text-warning",
  };

  const actionStyles = {
    primary: "bg-primary/15 text-primary hover:bg-primary/25 border border-primary/20",
    secondary: "bg-surface-secondary text-text-secondary hover:text-text-primary border border-border",
    danger: "bg-danger/15 text-danger hover:bg-danger/25 border border-danger/20",
  };

  return (
    <div className="relative" ref={ref}>
      <button
        onClick={() => setOpen((o) => !o)}
        className="relative w-8 h-8 rounded-lg bg-surface-secondary flex items-center justify-center text-text-muted hover:text-text-primary transition-colors"
      >
        <BellIcon className="w-4 h-4" />
        {count > 0 && (
          <span className="absolute -top-1 -right-1 w-4 h-4 rounded-full bg-danger text-[9px] font-bold text-white flex items-center justify-center animate-pulse">
            {count > 9 ? "9+" : count}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 top-10 w-96 bg-surface border border-border rounded-xl shadow-2xl z-50 flex flex-col overflow-hidden animate-fade-in">
          {/* Header */}
          <div className="flex items-center justify-between px-4 py-3 border-b border-border shrink-0">
            <span className="text-sm font-semibold text-text-primary">
              Notifications
              {count > 0 && (
                <span className="ml-2 px-1.5 py-0.5 rounded-full bg-danger/15 text-danger text-[10px] font-bold">
                  {count} new
                </span>
              )}
            </span>
            <div className="flex items-center gap-3">
              {count > 0 && (
                <button onClick={markAllRead} className="text-[10px] text-primary hover:underline">
                  Mark all read
                </button>
              )}
              {notifications.length > 0 && (
                <button onClick={clearAll} className="text-[10px] text-text-muted hover:text-text-primary">
                  Clear all
                </button>
              )}
            </div>
          </div>

          {/* Notification list */}
          <div className="overflow-y-auto max-h-[480px] divide-y divide-border/40">
            {notifications.length === 0 ? (
              <div className="py-12 text-center">
                <BellIcon className="w-8 h-8 text-text-muted mx-auto mb-3 opacity-40" />
                <p className="text-sm text-text-muted">No notifications yet</p>
                <p className="text-xs text-text-muted mt-1">Changes and mapping events appear here</p>
              </div>
            ) : (
              notifications.map((n) => (
                <div
                  key={n.id}
                  className={cn(
                    "px-4 py-3 transition-colors",
                    !n.read && "bg-primary/5 border-l-2 border-l-primary/40",
                    n.read && "hover:bg-surface-secondary/30"
                  )}
                >
                  {/* Top row: dot + title + dismiss */}
                  <div className="flex items-start gap-2.5">
                    <span
                      className={cn(
                        "mt-1.5 w-2 h-2 rounded-full shrink-0 transition-colors",
                        n.read ? "bg-border" : dotColor[n.type]
                      )}
                    />
                    <div className="flex-1 min-w-0">
                      <div className="flex items-start justify-between gap-2">
                        <p className={cn("text-xs font-semibold", titleColor[n.type])}>
                          {n.title}
                        </p>
                        <button
                          onClick={(e) => { e.stopPropagation(); dismiss(n.id); }}
                          className="text-text-muted hover:text-text-primary text-xs shrink-0 opacity-60 hover:opacity-100 transition-opacity"
                        >
                          ✕
                        </button>
                      </div>
                      <p className="text-xs text-text-secondary mt-0.5 leading-relaxed">
                        {n.message}
                      </p>
                      <p className="text-[10px] text-text-muted mt-1">
                        {formatRelative(n.timestamp)}
                      </p>

                      {/* Inline action buttons — rebuilt from sessionId on reload so they survive navigation */}
                      {buildActions(n).length > 0 && (
                        <div className="flex items-center gap-2 mt-2.5 flex-wrap">
                          {buildActions(n).map((action, i) => (
                            <button
                              key={i}
                              onClick={(e) => {
                                e.stopPropagation();
                                action.onClick();
                                // intentionally NOT calling markRead — user may want to use the other option
                              }}
                              className={cn(
                                "px-2.5 py-1 rounded-md text-[11px] font-medium transition-colors",
                                actionStyles[action.variant]
                              )}
                            >
                              {action.label}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function formatRelative(ts: number): string {
  const diff = Date.now() - ts;
  if (diff < 60_000) return "just now";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)}m ago`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)}h ago`;
  return new Date(ts).toLocaleDateString();
}

function BellIcon(props: React.SVGProps<SVGSVGElement>) {
  return (
    <svg
      {...props}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M6 8a6 6 0 0 1 12 0c0 7 3 9 3 9H3s3-2 3-9" />
      <path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" />
    </svg>
  );
}
