"use client";

import type { MouseEvent, ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import styles from "./person-link.module.css";

/**
 * A colleague's name that opens their public profile. Without a user id (a name typed into an
 * older charter, say) it renders as plain text, so callers never need to branch.
 */
export function PersonLink({ userId, children, className }: { userId?: string | null; children: ReactNode; className?: string }) {
  if (!userId) return <>{children}</>;
  return <Link href={`/people/${userId}`} className={[styles.link, className].filter(Boolean).join(" ")} onClick={(event: MouseEvent<HTMLAnchorElement>) => event.stopPropagation()}>{children}</Link>;
}
