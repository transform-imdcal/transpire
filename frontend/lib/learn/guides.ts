import { workspaceRoles, type WorkspaceRoleKey } from "@/lib/roles";
import { apiUrl } from "@/lib/api";
import { submitAnIdea } from "./guides/submit-an-idea";
import type { Guide } from "./types";

export const guides: Guide[] = [submitAnIdea];

export const guideBySlug = (slug: string) => guides.find((guide) => guide.slug === slug);

/**
 * Video and poster files.
 * - NEXT_PUBLIC_LEARN_MEDIA_SOURCE=s3: through the API, which checks the session and redirects
 *   to a signed link in the private bucket (learning/{guide}/{file}). The workspace is part of
 *   the API path, so the address is built per workspace.
 * - otherwise (development): from public/media/learn, made by scripts/build-learning-media.mjs.
 *   Not /learn, which is the page route.
 */
export function mediaUrl(guide: Guide, file: string) {
  if (process.env.NEXT_PUBLIC_LEARN_MEDIA_SOURCE === "s3") return apiUrl(`/learning-media/${guide.slug}/${file}`);
  return `/media/learn/${guide.slug}/${file}`;
}

/** Screenshots stay with the app: they change with it. */
export const shotUrl = (guide: Guide, shot: string) => `/media/learn/${guide.slug}/shots/${shot}.png`;

const rank = (keys: string[]) => Math.max(-1, ...keys.filter((key): key is WorkspaceRoleKey => key in workspaceRoles).map((key) => workspaceRoles[key].rank));

export const guideVisible = (guide: Guide, roles: string[]) => rank(roles) >= workspaceRoles[guide.audience].rank;

/** Video start of a scene, in seconds. */
export const sceneStart = (guide: Guide, scene: string) => guide.media.starts[scene] ?? 0;

export function formatDuration(seconds: number) {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
