"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowRight, Home, Lightbulb, Library, LogIn } from "lucide-react";
import { useEffect, useState } from "react";
import { apiRequest, type SessionIdentity } from "@/lib/api";
import { tenantPath, tenantSlugFromPathname } from "@/lib/tenant-routing";
import styles from "./workspace-not-found.module.css";

type State = { status: "loading" } | { status: "signed_in"; name: string } | { status: "signed_out" };

/** The 404 page: named after the workspace the address belongs to, with a way back in. */
export function WorkspaceNotFound() {
  const pathname = usePathname() ?? "";
  const slug = tenantSlugFromPathname(pathname);
  const [state, setState] = useState<State>({ status: slug ? "loading" : "signed_out" });

  useEffect(() => {
    if (!slug) return;
    let active = true;
    apiRequest("/auth/session")
      .then(async (response) => {
        if (!active) return;
        if (!response.ok) return setState({ status: "signed_out" });
        const identity = (await response.json()) as SessionIdentity;
        setState({ status: "signed_in", name: identity.tenant.name });
      })
      .catch(() => active && setState({ status: "signed_out" }));
    return () => { active = false; };
  }, [slug]);

  const to = (path: string) => (slug ? tenantPath(slug, path) : path);
  const name = state.status === "signed_in" ? state.name : null;

  return <main className={styles.page}>
    <header className={styles.top}>
      <Link href={slug ? to("/home") : "/"} aria-label="TRANSPIRE home">
        <Image src="/brand/transpire-logo.png" alt="TRANSPIRE" width={148} height={36} priority />
      </Link>
    </header>

    <section className={styles.card} aria-labelledby="not-found-title">
      <div className={styles.mark} aria-hidden="true">
        <span>4</span><span className={styles.bulb}><Lightbulb size={52} strokeWidth={1.6} /></span><span>4</span>
      </div>
      {slug ? <p className={styles.workspace} data-loading={state.status === "loading"}>
        {name ?? (state.status === "loading" ? "Finding your workspace" : "TRANSPIRE workspace")}
      </p> : null}
      <h1 id="not-found-title">This page isn’t here</h1>
      <p className={styles.lead}>
        {name
          ? <>The link may be old, or the page has moved. Everything else in <strong>{name}</strong> is where you left it.</>
          : "The link may be old, or the page has moved. Check the address, or head back to a page you know."}
      </p>
      <code className={styles.path}>{pathname}</code>

      <div className={styles.actions}>
        {state.status === "signed_in"
          ? <Link className={styles.primary} href={to("/home")}><Home size={17} aria-hidden="true" />Go to {name} home<ArrowRight size={16} aria-hidden="true" /></Link>
          : slug
            ? <Link className={styles.primary} href={to("/sign-in")}><LogIn size={17} aria-hidden="true" />Sign in to your workspace<ArrowRight size={16} aria-hidden="true" /></Link>
            : <Link className={styles.primary} href="/">Back to TRANSPIRE<ArrowRight size={16} aria-hidden="true" /></Link>}
      </div>
      {state.status === "signed_in" ? <nav className={styles.shortcuts} aria-label="Popular pages">
        <Link href={to("/ideas/new/v2")}><Lightbulb size={16} aria-hidden="true" />Submit an idea</Link>
        <Link href={to("/ideas")}><Library size={16} aria-hidden="true" />Idea Bank</Link>
      </nav> : null}
    </section>
  </main>;
}
