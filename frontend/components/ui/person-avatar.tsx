"use client";

import { useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import { initials } from "./people";
import styles from "./person-avatar.module.css";

// One request per person and photo version for the whole page session; a new photo is a new version.
const photos = new Map<string, Promise<string | null>>();

function loadPhoto(userId: string, version: number) {
  const key = `${userId}:${version}`;
  let pending = photos.get(key);
  if (!pending) {
    pending = apiRequest(`/profile/people/${userId}/photo?v=${version}`)
      .then(async (response) => response.ok ? URL.createObjectURL(await response.blob()) : null)
      .catch(() => null);
    photos.set(key, pending);
  }
  return pending;
}

/** A colleague's photo when they have one, otherwise their initials. */
export function PersonAvatar({ name, userId, photoVersion, size = "md" }: { name: string; userId?: string | null; photoVersion?: number | null; size?: "sm" | "md" | "lg" }) {
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!userId || !photoVersion) return;
    let active = true;
    void loadPhoto(userId, photoVersion).then((url) => { if (active) setSrc(url); });
    return () => { active = false; };
  }, [userId, photoVersion]);
  const shown = userId && photoVersion ? src : null;
  // eslint-disable-next-line @next/next/no-img-element -- a blob URL from an authenticated request; next/image adds nothing here
  return <span className={styles.avatar} data-size={size} aria-hidden="true">{shown ? <img src={shown} alt="" /> : initials(name)}</span>;
}
