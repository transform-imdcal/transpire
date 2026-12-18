"use client";

import { AlertTriangle, Check, Download, Globe2, MapPin, Network, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { ChangeEvent, FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { SidePanel } from "@/components/admin/side-panel";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SelectField } from "@/components/ui/select-field";
import { StatusPill } from "@/components/ui/workspace";
import register from "@/components/admin/admin-register.module.css";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import shared from "../admin.module.css";
import pickers from "../user-groups/groups.module.css";
import styles from "./department-heads.module.css";

type Scope = "site" | "country" | "group";
type Rule = { id: string; department_id: string; scope: Scope; site_id: string | null; country: string | null; place: string; membership_id: string | null; head_name: string | null; head_email: string | null; employee_id: string | null; attention: string; attention_label: string; attention_note: string };
type Department = { id: string; name: string; site_ids: string[]; applies_to_all_sites: boolean };
type Site = { id: string; name: string; country: string | null };
type Overview = { departments: Department[]; sites: Site[]; countries: string[]; rules: Rule[]; sites_without_country: number };
type Person = { membership_id: string; display_name: string; email: string; status?: string };
type Suggestion = { employee_id: string; display_name: string; email: string | null; location: string; reports: number; membership_id: string | null; can_approve: boolean };
type Draft = { department: Department; scope: Scope; site_id: string; country: string; head: Person | null; editing: boolean };

const scopeText: Record<Scope, { title: string; detail: string }> = {
  country: { title: "Country", detail: "Every site in one country. The usual choice." },
  site: { title: "Site", detail: "One site that has its own head." },
  group: { title: "Whole group", detail: "Everywhere without a country or site rule." },
};
const scopeIcon = (scope: Scope) => scope === "site" ? <MapPin size={14} aria-hidden="true" /> : scope === "country" ? <Globe2 size={14} aria-hidden="true" /> : <Network size={14} aria-hidden="true" />;

async function errorText(response: Response, fallback: string) {
  const payload = await response.json().catch(() => null) as { detail?: string | Array<{ msg: string }> } | null;
  return Array.isArray(payload?.detail) ? payload.detail[0]?.msg ?? fallback : payload?.detail ?? fallback;
}

/** Who heads each department, as rules for a site, a country or the whole group. */
export function DepartmentHeadsConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [filter, setFilter] = useState<"all" | "attention" | "missing">("all");
  const [query, setQuery] = useState("");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [removing, setRemoving] = useState<Rule | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    try {
      const response = await apiRequest("/admin/configuration/department-heads");
      if (response.status === 403) return router.replace("/home");
      if (!response.ok) throw new Error();
      setOverview(await response.json() as Overview);
    } catch { setError("Department heads could not be loaded. Retry in a moment."); }
  }, [router]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  const siteName = useMemo(() => new Map((overview?.sites ?? []).map((site) => [site.id, site])), [overview]);
  const rulesOf = useMemo(() => {
    const map = new Map<string, Rule[]>();
    for (const rule of overview?.rules ?? []) map.set(rule.department_id, [...(map.get(rule.department_id) ?? []), rule]);
    return map;
  }, [overview]);
  const attentionCount = (overview?.rules ?? []).filter((rule) => rule.attention).length;
  const missingCount = (overview?.departments ?? []).filter((department) => !rulesOf.get(department.id)?.length).length;
  const visible = (overview?.departments ?? []).filter((department) => {
    const rules = rulesOf.get(department.id) ?? [];
    if (filter === "attention" && !rules.some((rule) => rule.attention)) return false;
    if (filter === "missing" && rules.length) return false;
    const term = query.trim().toLocaleLowerCase();
    return !term || department.name.toLocaleLowerCase().includes(term) || rules.some((rule) => `${rule.head_name ?? ""} ${rule.place}`.toLocaleLowerCase().includes(term));
  });

  const done = (next: Overview, text: string) => { setOverview(next); setMessage(text); setError(""); };

  const saveRule = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!draft?.head) return;
    setBusy("save");
    try {
      const response = await apiRequest("/admin/configuration/department-heads", { method: "PUT", body: JSON.stringify({ department_id: draft.department.id, scope: draft.scope, site_id: draft.scope === "site" ? draft.site_id : null, country: draft.scope === "country" ? draft.country : null, membership_id: draft.head.membership_id }) });
      if (!response.ok) { setError(await errorText(response, "The department head could not be saved.")); return; }
      done(await response.json() as Overview, `${draft.head.display_name} now heads ${draft.department.name} for ${placeLabel(draft, siteName)}.`);
      setDraft(null);
    } finally { setBusy(""); }
  };

  const act = async (rule: Rule, kind: "confirm" | "remove") => {
    setBusy(rule.id);
    try {
      const response = await apiRequest(`/admin/configuration/department-heads/${rule.id}${kind === "confirm" ? "/confirm" : ""}`, { method: kind === "confirm" ? "POST" : "DELETE" });
      if (!response.ok) { setError(await errorText(response, "That change could not be made.")); return; }
      done(await response.json() as Overview, kind === "confirm" ? `${rule.head_name} stays as head for ${rule.place}.` : `Rule for ${rule.place} removed.`);
      setRemoving(null);
    } finally { setBusy(""); }
  };

  const download = async () => {
    setBusy("download");
    try {
      const response = await apiRequest("/admin/configuration/department-heads/export");
      if (!response.ok) { setError("The sheet could not be downloaded."); return; }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url; link.download = "department-heads.csv"; link.click();
      URL.revokeObjectURL(url);
    } finally { setBusy(""); }
  };

  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setBusy("upload");
    try {
      const response = await apiRequest("/admin/configuration/department-heads/import", { method: "POST", headers: { "Content-Type": "text/csv" }, body: file });
      if (!response.ok) { setError(await errorText(response, "The sheet could not be read.")); return; }
      const result = await response.json() as { saved: number; errors: string[] };
      await load();
      setMessage(`${result.saved} ${result.saved === 1 ? "head" : "heads"} saved from ${file.name}.`);
      setError(result.errors.length ? `${result.errors.length} ${result.errors.length === 1 ? "line was" : "lines were"} skipped: ${result.errors.slice(0, 5).join(" ")}${result.errors.length > 5 ? " …" : ""}` : "");
    } finally { setBusy(""); }
  };

  if (loading || !session) return <main className={shared.loading}>Loading administration</main>;

  return <AdminShell session={session} active="department_heads" title="Department heads"
    description="Who heads each department. A Department head approval step uses the most specific rule for the submitter: their site, then their country, then the whole group."
    actions={<>
      <button type="button" className={`${register.secondary} ${styles.withIcon}`} onClick={() => void download()} disabled={busy !== ""}><Download size={16} aria-hidden="true" />{busy === "download" ? "Preparing" : "Download sheet"}</button>
      <button type="button" className={`${register.secondary} ${styles.withIcon}`} onClick={() => fileInput.current?.click()} disabled={busy !== ""}><Upload size={16} aria-hidden="true" />{busy === "upload" ? "Reading" : "Upload sheet"}</button>
      <input ref={fileInput} type="file" accept=".csv,text/csv" hidden onChange={(event) => void upload(event)} />
    </>}>
    {message || error ? <div className={shared.notices}>
      {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
      {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    </div> : null}
    {overview?.sites_without_country ? <p className={styles.callout}><AlertTriangle size={16} aria-hidden="true" /><span>{overview.sites_without_country} {overview.sites_without_country === 1 ? "site has" : "sites have"} no country, so country rules can&apos;t reach {overview.sites_without_country === 1 ? "its" : "their"} people. <Link href="/admin/sites">Set countries on Sites</Link></span></p> : null}

    <section className={register.surface} aria-label="Department heads">
      <div className={register.toolbar}>
        <div className={register.segmented} role="group" aria-label="Show">
          <button type="button" aria-pressed={filter === "all"} onClick={() => setFilter("all")}>All departments</button>
          <button type="button" aria-pressed={filter === "attention"} onClick={() => setFilter("attention")}>Needs a look{attentionCount ? <span>{attentionCount}</span> : null}</button>
          <button type="button" aria-pressed={filter === "missing"} onClick={() => setFilter("missing")}>No head yet{missingCount ? <span>{missingCount}</span> : null}</button>
        </div>
        <label className={pickers.search}><Search aria-hidden="true" size={15} /><span className={pickers.srOnly}>Search</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Department, head or place" /></label>
      </div>
      {!overview ? <p className={pickers.empty}>Loading department heads</p> : !visible.length ? <p className={pickers.empty}>{filter === "attention" ? "Nothing needs a look." : filter === "missing" ? "Every department has a head." : "No departments match."}</p> :
        <div className={shared.tableWrap}><table className={`${register.table} ${styles.table}`}>
          <thead><tr><th>Department</th><th>Level</th><th>Where</th><th>Head</th><th>Status</th><th><span className={pickers.srOnly}>Actions</span></th></tr></thead>
          {visible.map((department) => {
            const rules = rulesOf.get(department.id) ?? [];
            const add = <button type="button" className={styles.addRule} onClick={() => setDraft({ department, scope: overview.countries.length ? "country" : "site", site_id: "", country: overview.countries.length === 1 ? overview.countries[0] : "", head: null, editing: false })}><Plus size={14} aria-hidden="true" />{rules.length ? "Add a rule" : "Set head"}</button>;
            return <tbody key={department.id} className={styles.department}>
              {rules.length ? rules.map((rule, index) => <tr key={rule.id} data-attention={Boolean(rule.attention)}>
                {index === 0 ? <th scope="rowgroup" rowSpan={rules.length + 1}><strong>{department.name}</strong></th> : null}
                <td><span className={styles.level}>{scopeIcon(rule.scope)}{scopeText[rule.scope].title}</span></td>
                <td>{rule.place}</td>
                <td>{rule.head_name ? <><strong>{rule.head_name}</strong><small className={styles.sub}>{[rule.employee_id, rule.head_email].filter(Boolean).join(" · ")}</small></> : <span className={styles.sub}>Nobody</span>}</td>
                <td>{rule.attention ? <><StatusPill tone="warning" icon={<AlertTriangle size={14} aria-hidden="true" />}>{rule.attention_label}</StatusPill>{rule.attention_note ? <small className={styles.sub}>{rule.attention_note}</small> : null}</> : <StatusPill tone="success">Set</StatusPill>}</td>
                <td><div className={register.actions}>
                  {rule.attention === "moved_department" || rule.attention === "moved_place" ? <button type="button" onClick={() => void act(rule, "confirm")} disabled={busy !== ""} title="The change in the HR file is fine: keep this head"><Check size={15} aria-hidden="true" /> Keep</button> : null}
                  <button type="button" onClick={() => setDraft({ department, scope: rule.scope, site_id: rule.site_id ?? "", country: rule.country ?? "", head: rule.membership_id && rule.head_name ? { membership_id: rule.membership_id, display_name: rule.head_name, email: rule.head_email ?? "" } : null, editing: true })}>Change</button>
                  <button type="button" onClick={() => setRemoving(rule)} aria-label={`Remove the ${department.name} rule for ${rule.place}`}><Trash2 size={15} aria-hidden="true" /></button>
                </div></td>
              </tr>) : <tr><th scope="rowgroup"><strong>{department.name}</strong></th><td colSpan={3}><span className={styles.sub}>No head yet. Department head steps are skipped for its people.</span></td><td><StatusPill>No head</StatusPill></td><td><div className={register.actions}>{add}</div></td></tr>}
              {rules.length ? <tr className={styles.addRow}><td colSpan={5}>{add}</td></tr> : null}
            </tbody>;
          })}
        </table></div>}
    </section>

    <SidePanel open={Boolean(draft)} onClose={() => setDraft(null)} title={draft ? `${draft.editing ? "Change" : "Set"} head of ${draft.department.name}` : "Department head"} description="Pick the place this head covers, then the person. Suggestions come from who reports to whom in the HR file.">
      {draft && overview ? <RuleForm draft={draft} overview={overview} busy={busy === "save"} onChange={setDraft} onSubmit={(event) => void saveRule(event)} /> : null}
    </SidePanel>
    <ConfirmDialog open={Boolean(removing)} title="Remove this rule?" description={removing ? `${removing.head_name ?? "Nobody"} will no longer head this department for ${removing.place}. People there fall back to the next wider rule, if there is one.` : ""} confirmLabel="Remove rule" busyLabel="Removing" busy={busy !== ""} onClose={() => setRemoving(null)} onConfirm={() => removing ? void act(removing, "remove") : undefined} />
  </AdminShell>;
}

function placeLabel(draft: Draft, sites: Map<string, Site>) {
  return draft.scope === "site" ? sites.get(draft.site_id)?.name ?? "the site" : draft.scope === "country" ? draft.country : "the whole group";
}

function RuleForm({ draft, overview, busy, onChange, onSubmit }: { draft: Draft; overview: Overview; busy: boolean; onChange: (draft: Draft) => void; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  const [suggestions, setSuggestions] = useState<Suggestion[] | null>(null);
  const [search, setSearch] = useState("");
  const [results, setResults] = useState<Person[]>([]);
  const sites = overview.sites.filter((site) => draft.department.applies_to_all_sites || draft.department.site_ids.includes(site.id));
  const placeReady = draft.scope === "group" || (draft.scope === "site" ? Boolean(draft.site_id) : Boolean(draft.country));
  const set = (patch: Partial<Draft>) => onChange({ ...draft, ...patch });

  useEffect(() => {
    if (!placeReady) return;
    let active = true;
    const params = new URLSearchParams({ department_id: draft.department.id, scope: draft.scope });
    if (draft.scope === "site") params.set("site_id", draft.site_id);
    if (draft.scope === "country") params.set("country", draft.country);
    apiRequest(`/admin/configuration/department-heads/suggestions?${params}`)
      .then(async (response) => { if (active) setSuggestions(response.ok ? await response.json() as Suggestion[] : []); })
      .catch(() => { if (active) setSuggestions([]); });
    return () => { active = false; };
  }, [draft.department.id, draft.scope, draft.site_id, draft.country, placeReady]);

  useEffect(() => {
    const term = search.trim();
    if (term.length < 2) return;
    const timer = window.setTimeout(async () => {
      const response = await apiRequest(`/admin/configuration/workflows/assignees?query=${encodeURIComponent(term)}`).catch(() => null);
      if (response?.ok) setResults(await response.json() as Person[]);
    }, 250);
    return () => window.clearTimeout(timer);
  }, [search]);

  return <form className={shared.form} onSubmit={onSubmit}>
    <fieldset className={styles.levels} disabled={draft.editing}>
      <legend>Covers</legend>
      {(["country", "site", "group"] as Scope[]).map((scope) => <label key={scope} data-checked={draft.scope === scope}>
        <input type="radio" name="scope" checked={draft.scope === scope} onChange={() => { setSuggestions(null); set({ scope }); }} />
        {scopeIcon(scope)}<span><strong>{scopeText[scope].title}</strong><small>{scopeText[scope].detail}</small></span>
      </label>)}
    </fieldset>
    {draft.scope === "country" ? overview.countries.length
      ? <SelectField id="rule-country" name="country" label="Country" value={draft.country} disabled={draft.editing} onChange={(country) => { setSuggestions(null); set({ country }); }} options={[{ value: "", label: "Choose a country" }, ...overview.countries.map((country) => ({ value: country, label: country, description: overview.sites.filter((site) => site.country === country).map((site) => site.name).join(", ") }))]} />
      : <p className={pickers.hint}>No site has a country yet. <Link href="/admin/sites">Set countries on Sites</Link>, or use a site or whole-group rule.</p> : null}
    {draft.scope === "site" ? <SelectField id="rule-site" name="site_id" label="Site" value={draft.site_id} disabled={draft.editing} onChange={(site_id) => { setSuggestions(null); set({ site_id }); }} options={[{ value: "", label: "Choose a site" }, ...sites.map((site) => ({ value: site.id, label: site.name, description: site.country ?? "No country set" }))]} /> : null}

    <fieldset className={pickers.memberPicker}>
      <legend>Head</legend>
      {draft.head ? <ul className={pickers.picked}><li><span><strong>{draft.head.display_name}</strong>{draft.head.email ? <small>{draft.head.email}</small> : null}</span><button type="button" onClick={() => set({ head: null })} aria-label="Choose someone else"><X size={14} aria-hidden="true" /></button></li></ul> : <>
        {placeReady ? <div className={styles.suggestions}>
          <span>Suggested from the HR file</span>
          {suggestions === null ? <p className={pickers.hint}>Looking at who reports to whom</p> : suggestions.length ? <ul>{suggestions.map((person) => <li key={person.employee_id}>
            <button type="button" disabled={!person.can_approve || !person.membership_id} onClick={() => person.membership_id && set({ head: { membership_id: person.membership_id, display_name: person.display_name, email: person.email ?? "" } })}>
              <strong>{person.display_name}</strong>
              <small>{person.reports} {person.reports === 1 ? "person reports" : "people report"} to them here · {person.location}{!person.can_approve ? " · no TRANSPIRE access yet" : ""}</small>
            </button>
          </li>)}</ul> : <p className={pickers.hint}>No one in this department and place has people reporting to them in the HR file. Search below.</p>}
        </div> : null}
        <div className={pickers.searchWrap}>
          <label className={pickers.search}><Search aria-hidden="true" size={15} /><span className={pickers.srOnly}>Find a person</span><input value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Or type a name or email" autoComplete="off" /></label>
          {search.trim().length >= 2 ? <ul className={pickers.results} role="listbox" aria-label="Matching people">
            {results.map((person) => <li key={person.membership_id}><button type="button" role="option" aria-selected={false} onClick={() => { set({ head: person }); setSearch(""); setResults([]); }}><strong>{person.display_name}</strong><small>{person.email}</small></button></li>)}
            {!results.length ? <li className={pickers.empty}>No one matches. Viewers can&apos;t approve.</li> : null}
          </ul> : null}
        </div>
      </>}
    </fieldset>
    <button className={shared.primary} type="submit" disabled={busy || !draft.head || !placeReady}>{busy ? "Saving" : "Save head"}</button>
  </form>;
}
