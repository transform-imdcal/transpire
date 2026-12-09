"use client";

import { Check, UserCog } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SearchableSelectField } from "@/components/ui/searchable-select-field";
import { SectionCard } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import styles from "./charter-defaults.module.css";

type Person = { user_id: string; display_name: string; email: string };
type SiteFacilitator = { site_id: string; site_name: string; oe_lead_user_id: string | null };
type Defaults = { oe_lead_user_id: string | null; sites: SiteFacilitator[]; people: Person[] };

/** Who facilitates Kaizens by default: one person per site, with a workspace-wide fallback. Saves on change. */
export function CharterDefaultsConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [defaults, setDefaults] = useState<Defaults | null>(null);
  const [state, setState] = useState<"idle" | "saving" | "saved">("idle");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const response = await apiRequest("/admin/configuration/charter-defaults");
      if (response.status === 401) return router.replace("/sign-in");
      if (response.status === 403) return router.replace("/home");
      if (!response.ok) throw new Error();
      setDefaults(await response.json() as Defaults);
    } catch { setError("Charter defaults couldn't be loaded. Retry in a moment."); }
  }, [router]);

  useEffect(() => { if (!session) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load, session]);

  const save = async (next: Defaults) => {
    setDefaults(next); setState("saving"); setError("");
    try {
      const response = await apiRequest("/admin/configuration/charter-defaults", { method: "PUT", body: JSON.stringify({ oe_lead_user_id: next.oe_lead_user_id, sites: next.sites.map(({ site_id, oe_lead_user_id }) => ({ site_id, oe_lead_user_id })) }) });
      const body = await response.json().catch(() => null) as Defaults | { detail?: string } | null;
      if (!response.ok) throw new Error((body as { detail?: string } | null)?.detail ?? "That change didn't save.");
      setDefaults(body as Defaults); setState("saved");
    } catch (caught) { setError(caught instanceof Error ? caught.message : "That change didn't save."); setState("idle"); }
  };

  if (loading || !session) return <main className={styles.loading}>Opening charter defaults</main>;
  const options = [{ value: "", label: "No default" }, ...(defaults?.people ?? []).map((person) => ({ value: person.user_id, label: person.display_name, description: person.email }))];
  const siteOptions = [{ value: "", label: "Use the workspace default" }, ...options.slice(1)];

  return <AdminShell session={session} active="charter_defaults" title="Charter defaults" description="A Kaizen's charter starts with this OE Lead / Facilitator. The team can still change it."
    actions={<span className={styles.state} data-state={state} aria-live="polite">{state === "saving" ? "Saving…" : state === "saved" ? <><Check size={15} aria-hidden="true" />All changes saved</> : "Changes save automatically"}</span>}>
    {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    {defaults ? <div className={styles.stack}>
      <SectionCard icon={<UserCog size={17} />} title="Workspace default">
        <div className={styles.field}>
          <SearchableSelectField id="default-oe-lead" name="oe_lead_user_id" label="OE Lead / Facilitator" value={defaults.oe_lead_user_id ?? ""} options={options} placeholder="No default" onChange={(value) => void save({ ...defaults, oe_lead_user_id: value || null })} />
          <small>Used for sites without their own facilitator below.</small>
        </div>
      </SectionCard>
      {defaults.sites.length ? <SectionCard icon={<UserCog size={17} />} title="By site">
        <table className={styles.table}>
          <thead><tr><th scope="col">Site</th><th scope="col">OE Lead / Facilitator</th></tr></thead>
          <tbody>{defaults.sites.map((site) => <tr key={site.site_id}>
            <th scope="row">{site.site_name}</th>
            <td><SearchableSelectField id={`site-${site.site_id}`} name={`site-${site.site_id}`} label={`OE Lead / Facilitator for ${site.site_name}`} value={site.oe_lead_user_id ?? ""} options={siteOptions} placeholder="Use the workspace default" onChange={(value) => void save({ ...defaults, sites: defaults.sites.map((item) => item.site_id === site.site_id ? { ...item, oe_lead_user_id: value || null } : item) })} /></td>
          </tr>)}</tbody>
        </table>
      </SectionCard> : null}
    </div> : <p className={styles.loading}>Loading…</p>}
  </AdminShell>;
}
