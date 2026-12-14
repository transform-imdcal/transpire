"use client";

import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { apiRequest } from "@/lib/api";
import { tenantPath } from "@/lib/tenant-routing";

// One lookup per page view, shared by every link on the landing page.
let lookup: Promise<string | null> | null = null;

function currentWorkspace(): Promise<string | null> {
  lookup ??= apiRequest("/auth/current-workspace")
    .then(async (response) => response.ok ? (await response.json() as { slug: string }).slug : null)
    .catch(() => null);
  return lookup;
}

type Props = {
  className?: string;
  /** Workspace path to open when already signed in, e.g. "/home". */
  signedInPath: string;
  signedInLabel: ReactNode;
  children: ReactNode;
};

/** A "Sign in" link that becomes a link into the workspace when a session is still valid. */
export function SessionAwareLink({ className, signedInPath, signedInLabel, children }: Props) {
  const [workspace, setWorkspace] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    const check = () => { void currentWorkspace().then((slug) => { if (active) setWorkspace(slug); }); };
    check();
    const onPageShow = (event: PageTransitionEvent) => {
      if (!event.persisted) return;
      lookup = null;
      check();
    };
    window.addEventListener("pageshow", onPageShow);
    return () => { active = false; window.removeEventListener("pageshow", onPageShow); };
  }, []);

  return workspace
    ? <Link className={className} href={tenantPath(workspace, signedInPath)}>{signedInLabel}</Link>
    : <Link className={className} href="/sign-in" scroll>{children}</Link>;
}
