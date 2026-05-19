/**
 * Imperative navigation helper — lets Zustand stores and Socket providers
 * do client-side navigation without a full page reload (preserving store state).
 * Usage: call setRouter(router) in a client component near the root,
 * then navigate(href) from anywhere.
 */
import type { AppRouterInstance } from "next/dist/shared/lib/app-router-context.shared-runtime";

let _router: AppRouterInstance | null = null;

export function setRouter(router: AppRouterInstance) {
  _router = router;
}

export function navigate(href: string) {
  if (_router) {
    _router.push(href);
  } else {
    // Fallback for when router isn't registered yet
    window.location.href = href;
  }
}
