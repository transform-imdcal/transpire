"use client";

import Image from "next/image";
import { useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import styles from "./profile-avatar.module.css";

// Remembered per signed-in user for the page session so every navigation does not re-request a
// photo that does not exist. Keyed by user so a different account signing in starts afresh.
const photoKnownMissing = new Set<string>();

export function ProfileAvatar({ name, userId, size = "standard", hasPhoto }: { name: string; userId: string; size?: "standard" | "large"; hasPhoto?: boolean }) {
  const [photo, setPhoto] = useState<{ userId: string; url: string } | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const refresh = () => { photoKnownMissing.delete(userId); setRevision(Date.now()); };
    window.addEventListener("transpire:profile-photo-updated", refresh);
    return () => window.removeEventListener("transpire:profile-photo-updated", refresh);
  }, [userId]);

  useEffect(() => {
    if (hasPhoto === false || (hasPhoto === undefined && photoKnownMissing.has(userId))) return;
    let active = true;
    let objectUrl = "";
    // The user id is part of the URL so a browser-cached photo can never belong to someone else.
    apiRequest(`/profile/photo?u=${encodeURIComponent(userId)}&v=${revision}`, { cache: "no-cache" })
      .then(async (response) => {
        if (!response.ok) { if (response.status === 404) photoKnownMissing.add(userId); if (active) setPhoto(null); return; }
        objectUrl = URL.createObjectURL(await response.blob());
        if (active) setPhoto({ userId, url: objectUrl });
      })
      .catch(() => undefined);
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [hasPhoto, revision, userId]);

  // A photo loaded for another account (before a different person signed in) is never shown.
  const visiblePhoto = hasPhoto === false || photo?.userId !== userId ? "" : photo.url;

  return <span className={styles.avatar} data-size={size} aria-hidden="true">
    {visiblePhoto ? <Image src={visiblePhoto} alt="" fill sizes={size === "large" ? "88px" : "40px"} unoptimized /> : <strong>{initials(name)}</strong>}
  </span>;
}

function initials(name: string) {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  return (parts.length > 1 ? `${parts[0][0]}${parts.at(-1)?.[0] ?? ""}` : parts[0]?.slice(0, 2) ?? "IN").toUpperCase();
}
