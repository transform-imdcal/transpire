"use client";

import { Plus, X } from "lucide-react";
import { KeyboardEvent, useMemo, useState } from "react";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { SearchField } from "@/components/ui/search-field";
import { apiRequest } from "@/lib/api";
import shared from "../admin.module.css";
import styles from "@/components/admin/admin-register.module.css";

type Site = { id: string; code: string; name: string; is_active: boolean; hr_names?: string[]; guidance?: Record<string, unknown> };
type GroupResult = { target_name: string; applied: boolean; sources: { id: string; name: string; people: number; ideas: number; charters: number }[]; people: number; ideas: number; charters: number; department_links: number; workflow_versions: number; hr_names_added: string[] };

const isPattern = (name: string) => /[*?]/.test(name);
const normalise = (value: string) => value.split(/\s+/).filter(Boolean).join(" ").toLocaleLowerCase();
/** The same rule the server uses: * any run of characters, ? one character, ignoring case. */
const globMatches = (pattern: string, text: string) => new RegExp(`^${normalise(pattern).replace(/[.+^${}()|[\]\\]/g, "\\$&").replace(/\*/g, ".*").replace(/\?/g, ".")}$`).test(normalise(text));
export const groupedInto = (site: Site) => site.guidance?.merged_into ? String(site.guidance.merged_into_name ?? "another site") : null;
const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

/** HR location texts that place people at a site: exact names, or patterns such as neou_*. */
export function HrNamesField({ id, initial }: { id: string; initial: string[] }) {
  const [names, setNames] = useState(initial);
  const [draft, setDraft] = useState("");
  const add = () => {
    const parts = draft.split(/[,\n]/).map((part) => part.split(/\s+/).filter(Boolean).join(" ")).filter(Boolean);
    setNames((current) => [...current, ...parts.filter((part, index) => !current.some((name) => name.toLocaleLowerCase() === part.toLocaleLowerCase()) && parts.findIndex((other) => other.toLocaleLowerCase() === part.toLocaleLowerCase()) === index)]);
    setDraft("");
  };
  const onKey = (event: KeyboardEvent<HTMLInputElement>) => { if (event.key === "Enter") { event.preventDefault(); add(); } };
  return <div className={shared.field}>
    <label htmlFor={id}>HR locations</label>
    {names.map((name) => <input key={name} type="hidden" name="hr_names" value={name} />)}
    {names.length ? <ul className={styles.hrNames} aria-label="HR locations of this site">
      {names.map((name) => <li key={name} data-pattern={isPattern(name)}>
        <code>{name}</code>{isPattern(name) ? <small>pattern</small> : null}
        <button type="button" aria-label={`Remove ${name}`} onClick={() => setNames((current) => current.filter((item) => item !== name))}><X size={13} aria-hidden="true" /></button>
      </li>)}
    </ul> : null}
    <div className={styles.hrNameAdd}>
      <input id={id} value={draft} maxLength={400} onChange={(event) => setDraft(event.target.value)} onKeyDown={onKey} placeholder="neou_1300, neou_*" />
      <button type="button" className={styles.secondary} onClick={add} disabled={!draft.trim()}><Plus size={15} aria-hidden="true" />Add</button>
    </div>
    <small>Location text from the HR file. Use * for patterns, e.g. neou_*, so future cost centres join this site. Add as many as you need, separated by commas.</small>
  </div>;
}

/** Fold sites that already exist into this one: people, ideas and HR locations move here. */
export function GroupSitesSection({ site, sites, onDone }: { site: Site; sites: Site[]; onDone: (message: string, isError?: boolean) => Promise<void> }) {
  const candidates = useMemo(() => sites.filter((item) => item.id !== site.id && !groupedInto(item)).sort((a, b) => a.name.localeCompare(b.name)), [site.id, sites]);
  const patterns = (site.hr_names ?? []).filter(isPattern);
  const matching = candidates.filter((item) => patterns.some((pattern) => globMatches(pattern, item.name) || globMatches(pattern, String(item.guidance?.hr_name ?? "")) || globMatches(pattern, item.code)));
  const [chosen, setChosen] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  const [preview, setPreview] = useState<GroupResult | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const shown = candidates.filter((item) => !query.trim() || `${item.name} ${item.code}`.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase()));

  const call = async (mode: "preview" | "apply") => {
    setBusy(mode); setError("");
    try {
      const response = await apiRequest(`/admin/configuration/master-data/site/${site.id}/group?mode=${mode}`, { method: "POST", body: JSON.stringify({ site_ids: chosen }) });
      const body = await response.json().catch(() => null) as (GroupResult & { detail?: string }) | null;
      if (!response.ok || !body) { setError(body?.detail ?? "The sites could not be grouped."); return null; }
      return body;
    } catch { setError("Configuration is temporarily unavailable."); return null; }
    finally { setBusy(""); }
  };
  const toggle = (id: string, on: boolean) => { setPreview(null); setChosen((current) => on ? [...current, id] : current.filter((item) => item !== id)); };

  if (!candidates.length) return null;
  return <section className={styles.groupSites} aria-labelledby={`group-${site.id}`}>
    <h3 id={`group-${site.id}`}>Group existing sites into {site.name}</h3>
    <p className={shared.muted}>For sites HR already created from these locations. Their people, ideas, charters, departments and approval conditions move to {site.name}, and they leave the site lists.</p>
    {matching.length ? <button type="button" className={styles.secondary} onClick={() => { setPreview(null); setChosen(Array.from(new Set([...chosen, ...matching.map((item) => item.id)]))); }}>Select the {plural(matching.length, "site")} matching {patterns.join(", ")}</button> : null}
    {candidates.length > 8 ? <SearchField id={`group-${site.id}-search`} label="Search sites" value={query} onChange={setQuery} placeholder="Search name or code" resultCount={shown.length} /> : null}
    <fieldset className={`${styles.siteScope} ${styles.groupList}`}>
      <legend className={shared.srOnly}>Sites to group</legend>
      {shown.map((item) => <label key={item.id} data-selected={chosen.includes(item.id)}>
        <input type="checkbox" checked={chosen.includes(item.id)} onChange={(event) => toggle(item.id, event.target.checked)} />
        <span>{item.name}{item.guidance?.source === "hr" ? <> <span className={styles.code}>HR</span></> : null}{!item.is_active ? <small> · inactive</small> : null}</span>
      </label>)}
    </fieldset>
    {preview ? <div className={styles.groupSummary} role="status">
      <strong>{plural(preview.sources.length, "site")} into {preview.target_name}</strong>
      <span>{plural(preview.people, "person", "people")} · {plural(preview.ideas, "idea")} · {plural(preview.charters, "charter")} · {plural(preview.department_links, "department link")}{preview.workflow_versions ? ` · ${plural(preview.workflow_versions, "workflow version")} updated` : ""}</span>
      {preview.hr_names_added.length ? <small>HR locations added: {preview.hr_names_added.join(", ")}</small> : null}
    </div> : null}
    {error ? <p className={styles.groupError} role="alert">{error}</p> : null}
    <div className={styles.panelFooter}>
      {preview
        ? <button type="button" className={shared.primary} disabled={busy !== ""} onClick={() => setConfirming(true)}>Group {plural(chosen.length, "site")}</button>
        : <button type="button" className={styles.secondary} disabled={!chosen.length || busy !== ""} onClick={() => void (async () => setPreview(await call("preview")))()}>{busy === "preview" ? "Checking" : chosen.length ? `Preview ${plural(chosen.length, "site")}` : "Choose sites to group"}</button>}
    </div>
    <ConfirmDialog open={confirming} tone="danger" title={`Group ${plural(chosen.length, "site")} into ${site.name}?`}
      description={`${preview ? `${plural(preview.people, "person", "people")}, ${plural(preview.ideas, "idea")} and ${plural(preview.charters, "charter")} move to ${site.name}. ` : ""}Idea references already issued stay as they are. This cannot be undone automatically.`}
      confirmLabel="Group sites" busyLabel="Grouping" busy={busy === "apply"} onClose={() => setConfirming(false)}
      onConfirm={async () => { const result = await call("apply"); setConfirming(false); if (result) { setChosen([]); setPreview(null); await onDone(`${plural(result.sources.length, "site")} grouped into ${result.target_name}.`); } }} />
  </section>;
}
