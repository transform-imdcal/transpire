"use client";

import { useEffect, useState } from "react";
import { apiRequest } from "@/lib/api";
import styles from "./organisation-tag.module.css";

/** Organisation name → colour slot, as the HR directory overview assigns them. */
export type OrganisationColours = Map<string, number>;

export function OrganisationTag({ name, colour }: { name: string; colour?: number }) {
  return <span className={styles.tag} data-colour={colour ?? 0} title={`Organisation: ${name}`}><span>{name}</span></span>;
}

export function OrganisationDot({ colour }: { colour?: number }) {
  return <span className={styles.dot} data-colour={colour ?? 0} aria-hidden="true" />;
}

export function coloursFrom(sources: { name: string; colour: number }[]): OrganisationColours {
  return new Map(sources.map((source) => [source.name, source.colour]));
}

/** For pages that don't already load the directory overview. Empty until it arrives, or if it fails. */
export function useOrganisationColours(enabled = true): OrganisationColours {
  const [colours, setColours] = useState<OrganisationColours>(() => new Map());
  useEffect(() => {
    if (!enabled) return;
    let live = true;
    void apiRequest("/admin/directory").then(async (response) => {
      if (!response.ok || !live) return;
      const overview = await response.json() as { sources: { name: string; colour: number }[] };
      if (live) setColours(coloursFrom(overview.sources));
    }).catch(() => undefined);
    return () => { live = false; };
  }, [enabled]);
  return colours;
}
