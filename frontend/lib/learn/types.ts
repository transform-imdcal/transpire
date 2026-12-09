import type { WorkspaceRoleKey } from "@/lib/roles";

export type Rect = { x: number; y: number; w: number; h: number };

/** Timings and screenshot rects written by scripts/build-learning-media.mjs. */
export type GuideMedia = {
  duration: number;
  /** Start of each video scene, in seconds. */
  starts: Record<string, number>;
  /** Screenshot height (page CSS px, 1600 wide) and the named element rects in it. */
  shots: Record<string, { h: number; rects: Record<string, Rect> }>;
};

/** One moment of an animated pane: a screenshot, optionally zoomed to an element with a callout. */
export type Beat = {
  shot: string;
  /** Rect key in the screenshot to zoom to and outline. Omit for the whole screen. */
  focus?: string;
  /** Callout label, 3–5 words. */
  label?: string;
  /** How long to hold, in ms. Flipbook frames use a short hold. Default 2200. */
  hold?: number;
};

export type Topic = {
  id: string;
  /** Video scene this topic matches; "Watch this part" seeks to its start. */
  scene: string;
  title: string;
  points: string[];
  tip?: string;
  mistake?: string;
  /** Describes the pane for screen readers. */
  alt: string;
  pane: Beat[];
};

export type Chapter = {
  id: string;
  /** Short label on the chapter strip under the video. */
  label: string;
  title: string;
  step?: number;
  /** Scene where this chapter starts in the video. */
  scene: string;
  topics: Topic[];
};

export type Guide = {
  slug: string;
  title: string;
  summary: string;
  /** Lowest role that sees this guide in the hub. */
  audience: WorkspaceRoleKey;
  steps: number;
  video: { sources: Array<{ file: string; media?: string }>; poster: string };
  media: GuideMedia;
  chapters: Chapter[];
};
