"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { setRouter } from "@/lib/navigation";

/**
 * Registers the Next.js router so stores and socket providers can do
 * client-side navigation (no full page reload → Zustand state is preserved).
 */
export function RouterInitializer() {
  const router = useRouter();
  useEffect(() => {
    setRouter(router);
  }, [router]);
  return null;
}
