"use client";

/** Per-browser guide progress. Phase 1 keeps it local; nothing is sent to the server. */
const key = (slug: string, part: "t" | "done") => `transpire:learn:${slug}:${part}`;

export type GuideProgress = { position: number; watched: boolean };

export function readProgress(slug: string): GuideProgress {
  try {
    return { position: Number(localStorage.getItem(key(slug, "t")) ?? 0) || 0, watched: localStorage.getItem(key(slug, "done")) === "1" };
  } catch {
    return { position: 0, watched: false };
  }
}

export function savePosition(slug: string, seconds: number) {
  try { localStorage.setItem(key(slug, "t"), String(Math.floor(seconds))); } catch { /* storage full or blocked */ }
}

export function markWatched(slug: string) {
  try { localStorage.setItem(key(slug, "done"), "1"); localStorage.removeItem(key(slug, "t")); } catch { /* storage blocked */ }
}
