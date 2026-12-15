"use client";

import { useEffect } from "react";
import { apiRequest } from "@/lib/api";
import { isTenantScopedPath, tenantPath } from "@/lib/tenant-routing";

/**
 * Where the installed desktop app opens: the person's workspace if they're still signed in,
 * otherwise sign-in. "?to=/ideas/new" (app shortcuts) opens that page inside the workspace.
 */
export default function LaunchPage() {
  useEffect(() => {
    let active = true;
    const requested = new URLSearchParams(window.location.search).get("to") ?? "/home";
    // Only a workspace page, never an outside address.
    const target = requested.startsWith("/") && !requested.startsWith("//") && isTenantScopedPath(requested) ? requested : "/home";
    void apiRequest("/auth/current-workspace")
      .then(async (response) => response.ok ? (await response.json() as { slug: string }).slug : null)
      .catch(() => null)
      .then((slug) => {
        if (!active) return;
        window.location.replace(slug ? tenantPath(slug, target) : "/sign-in");
      });
    return () => { active = false; };
  }, []);

  return <main style={{ display: "grid", minHeight: "100dvh", placeItems: "center", color: "var(--muted, #5b6472)" }} aria-busy="true">
    Opening TRANSPIRE…
  </main>;
}
