"use client";

import { useCallback, useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";

export type GuideState = "on" | "off" | "deleted";

/** This workspace's guide states (turned off or deleted by an admin). Guides not listed are on. */
export function useGuideStates(enabled: boolean) {
  const [states, setStates] = useState<Record<string, GuideState>>({});
  const [ready, setReady] = useState(false);

  useEffect(() => {
    if (!enabled) return;
    let live = true;
    apiRequest("/learning/guides")
      .then(async (response) => { if (live && response.ok) setStates(((await response.json()) as { states: Record<string, GuideState> }).states); })
      .catch(() => undefined)
      .finally(() => { if (live) setReady(true); });
    return () => { live = false; };
  }, [enabled]);

  const change = useCallback(async (slug: string, state: GuideState) => {
    const response = await apiRequest(`/admin/learning/guides/${slug}`, { method: "PUT", body: JSON.stringify({ state }) });
    if (!response.ok) throw new Error(((await response.json().catch(() => ({}))) as { detail?: string }).detail || "That change didn't save. Retry in a moment.");
    setStates(((await response.json()) as { states: Record<string, GuideState> }).states);
  }, []);

  return { states, ready, change, stateOf: (slug: string): GuideState => states[slug] ?? "on" };
}
