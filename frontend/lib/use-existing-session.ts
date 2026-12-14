"use client";

import { useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import { tenantSlugFromPathname } from "@/lib/tenant-routing";

type WorkspaceChoice = { slug: string };

/**
 * The workspace slug of a session cookie that is still valid, or null.
 * On a workspace URL (/t/{slug}/…) only that workspace's session counts; elsewhere
 * any live session does. Re-checks when the page comes back from the back/forward cache.
 */
export function useExistingSession(enabled = true) {
  const [workspaceSlug, setWorkspaceSlug] = useState<string | null>(null);
  const [checking, setChecking] = useState(enabled);

  useEffect(() => {
    if (!enabled) return;
    let active = true;

    const check = async () => {
      const tenantSlug = tenantSlugFromPathname(window.location.pathname);
      try {
        const response = await apiRequest(tenantSlug ? "/auth/session" : "/auth/current-workspace");
        if (!active) return;
        if (!response.ok) { setWorkspaceSlug(null); return; }
        if (tenantSlug) { setWorkspaceSlug(tenantSlug); return; }
        const workspace = await response.json() as WorkspaceChoice;
        if (active) setWorkspaceSlug(workspace.slug);
      } catch {
        if (active) setWorkspaceSlug(null);
      } finally {
        if (active) setChecking(false);
      }
    };

    void check();
    const onPageShow = (event: PageTransitionEvent) => { if (event.persisted) void check(); };
    window.addEventListener("pageshow", onPageShow);
    return () => {
      active = false;
      window.removeEventListener("pageshow", onPageShow);
    };
  }, [enabled]);

  return { workspaceSlug, checking };
}
