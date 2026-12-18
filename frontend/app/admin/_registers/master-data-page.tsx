"use client";

import { pillarOptions } from "@/lib/approval-flow";
import { Pencil, Plus, Power } from "lucide-react";
import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import type { AdminRoute } from "@/components/admin/admin-nav";
import { SidePanel, StatusFilter, type StatusFilterValue } from "@/components/admin/side-panel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SearchField } from "@/components/ui/search-field";
import { SelectField } from "@/components/ui/select-field";
import { StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import shared from "../admin.module.css";
import styles from "@/components/admin/admin-register.module.css";
import { GroupSitesSection, HrNamesField, groupedInto } from "./site-grouping";

export type Kind = "site" | "department" | "category" | "subcategory" | "capex_subtype";
export type Item = { id: string; kind: Kind; code: string; short_code?: string | null; name: string; parent_id: string | null; site_ids: string[]; applies_to_all_sites: boolean; is_active: boolean; sort_order: number; guidance?: Record<string, unknown>; hr_names?: string[]; country?: string | null };
/** "neou_1300, neou_* +3": the HR locations a site takes beyond its own name. */
const hrSummary = (item: Item) => {
  const names = (item.hr_names ?? []).filter((name) => name.toLocaleLowerCase() !== item.name.toLocaleLowerCase());
  return names.length ? `HR: ${names.slice(0, 3).join(", ")}${names.length > 3 ? ` +${names.length - 3}` : ""}` : "";
};
const pillarOf = (item: Item) => String(item.guidance?.pillar ?? "cost");
const pillarLabel = (value: string) => pillarOptions.find((option) => option.value === value)?.label ?? value;
/** Prompts shown to contributors when they pick a subcategory; each one optional. */
const guidanceFields = [
  { key: "title_template", label: "Title structure", hint: "e.g. Reduce [waste] in [process] by [change]" },
  { key: "problem", label: "Typical problem", hint: "The current condition people usually describe" },
  { key: "business_case", label: "Business-case direction", hint: "How the change creates value" },
  { key: "kpi", label: "Typical KPI", hint: "The measure that shows the improvement" },
] as const;
type Registers = Record<Kind, Item[]>;

const labels: Record<Kind, { singular: string; plural: string }> = {
  site: { singular: "Site", plural: "Sites" },
  department: { singular: "Department", plural: "Departments" },
  category: { singular: "Category", plural: "Categories" },
  subcategory: { singular: "Subcategory", plural: "Subcategories" },
  capex_subtype: { singular: "CAPEX sub-category", plural: "CAPEX sub-categories" },
};

type PageConfig = { route: AdminRoute; description: string; empty: string; related: Kind[] };
const pages: Record<"site" | "department" | "category" | "capex_subtype", PageConfig> = {
  site: { route: "sites", description: "Locations people choose when they submit an idea. Added automatically from the HR directory.", empty: "Sites appear here after the first HR file. You can also add one yourself.", related: ["department"] },
  department: { route: "departments", description: "Teams within your sites. Added automatically from the HR directory, at the sites where HR has people in them.", empty: "Departments appear here after the first HR file. You can also add one yourself.", related: ["site"] },
  category: { route: "categories", description: "SQDCP pillars, their categories and subcategories. Contributors see the categories of the pillars they pick.", empty: "Add the first category to start classifying ideas.", related: ["subcategory"] },
  capex_subtype: { route: "capex_subtypes", description: "The sub-categories people choose for a Capex Project. Deactivate one to stop new ideas using it; existing ideas keep theirs.", empty: "Add the first CAPEX sub-category people can choose.", related: [] },
};

const empty = (): Registers => ({ site: [], department: [], category: [], subcategory: [], capex_subtype: [] });
/** Lowercase for running text, keeping acronyms such as CAPEX. */
const lc = (text: string) => text.replace(/^[A-Z](?=[a-z])/, (letter) => letter.toLowerCase());
const slugify = (value: string) => value.toLocaleLowerCase().trim().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
const errorDetail = async (response: Response, fallback: string) => ((await response.json().catch(() => null)) as { detail?: string } | null)?.detail ?? fallback;

type Editor = { mode: "create" } | { mode: "edit"; item: Item } | { mode: "children"; item: Item } | null;

export function MasterDataPage({ kind }: { kind: keyof typeof pages }) {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const config = pages[kind];
  const [registers, setRegisters] = useState<Registers>(empty);
  const [loaded, setLoaded] = useState(false);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState<StatusFilterValue>("active");
  const [siteFilter, setSiteFilter] = useState("");
  const [pillarFilter, setPillarFilter] = useState("");
  const [editingChild, setEditingChild] = useState<string | null>(null);
  const [editor, setEditor] = useState<Editor>(null);
  const [deactivating, setDeactivating] = useState<Item | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [bulkDeactivating, setBulkDeactivating] = useState(false);
  const selectable = kind === "category";
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const flash = (text: string, isError = false) => { setMessage(isError ? "" : text); setError(isError ? text : ""); };

  const load = useCallback(async () => {
    const kinds = [kind, ...config.related];
    try {
      const responses = await Promise.all(kinds.map((entry) => apiRequest(`/admin/configuration/master-data/${entry}`)));
      if (responses.some((response) => response.status === 401)) return router.replace("/sign-in");
      if (responses.some((response) => response.status === 403)) return router.replace("/home");
      const next = empty();
      await Promise.all(kinds.map(async (entry, index) => { if (responses[index].ok) next[entry] = await responses[index].json() as Item[]; }));
      setRegisters(next);
      if (responses.some((response) => !response.ok)) setError(`Some ${lc(labels[kind].plural)} could not be loaded. Retry in a moment.`);
      return next;
    } catch { setError("TRANSPIRE could not reach the configuration service. Check the connection, then retry."); }
    finally { setLoaded(true); }
  }, [config.related, kind, router]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  const items = registers[kind];
  const sites = registers.site;
  const siteName = useMemo(() => new Map(sites.map((site) => [site.id, site.name])), [sites]);

  const scopeLabel = (item: Item) => item.applies_to_all_sites ? "All sites" : item.site_ids.map((id) => siteName.get(id) ?? "Unknown site").join(", ") || "No sites";
  const departmentsAtSite = (site: Item) => registers.department.filter((department) => department.is_active && (department.applies_to_all_sites || department.site_ids.includes(site.id))).length;
  const children = (item: Item) => registers.subcategory.filter((child) => child.parent_id === item.id);

  const inPillar = items.filter((item) => !pillarFilter || pillarOf(item) === pillarFilter);
  const counts = { active: inPillar.filter((item) => item.is_active).length, inactive: inPillar.filter((item) => !item.is_active).length, all: inPillar.length };
  const visible = useMemo(() => {
    const term = query.trim().toLocaleLowerCase();
    return items.filter((item) => (status === "all" || item.is_active === (status === "active"))
      && (!siteFilter || item.applies_to_all_sites || item.site_ids.includes(siteFilter))
      && (!pillarFilter || pillarOf(item) === pillarFilter)
      && (!term || `${item.name} ${item.code}`.toLocaleLowerCase().includes(term)));
  }, [items, pillarFilter, query, siteFilter, status]);

  const selectedVisible = visible.filter((item) => selected.has(item.id));
  const allVisibleSelected = visible.length > 0 && selectedVisible.length === visible.length;
  const someVisibleSelected = selectedVisible.length > 0 && !allVisibleSelected;
  const toActivate = selectedVisible.filter((item) => !item.is_active);
  const toDeactivate = selectedVisible.filter((item) => item.is_active);
  const toggleOne = (id: string) => setSelected((current) => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  const toggleAllVisible = () => setSelected(allVisibleSelected ? new Set() : new Set(visible.map((item) => item.id)));

  const setActiveMany = async (targets: Item[], isActive: boolean) => {
    if (!targets.length) return;
    setBusy("bulk"); flash("");
    try {
      const results = await Promise.all(targets.map((item) => apiRequest(`/admin/configuration/master-data/${item.kind}/${item.id}`, { method: "PATCH", body: JSON.stringify({ is_active: isActive }) }).then((response) => response.ok).catch(() => false)));
      const failed = results.filter((ok) => !ok).length;
      const done = targets.length - failed;
      const noun = (count: number) => lc(count === 1 ? labels[kind].singular : labels[kind].plural);
      if (failed) flash(`${done ? `${done} ${noun(done)} ${isActive ? "reactivated" : "deactivated"}. ` : ""}${failed} ${noun(failed)} could not be changed. Retry in a moment.`, true);
      else flash(`${done} ${noun(done)} ${isActive ? "reactivated" : "deactivated"}.`);
      setSelected(new Set(targets.filter((_, index) => !results[index]).map((item) => item.id)));
      await load();
    } finally { setBusy(""); }
  };

  const save = async (event: FormEvent<HTMLFormElement>, target: Kind, existing?: Item, parentId?: string) => {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const prompts = Object.fromEntries(guidanceFields.map((field) => [field.key, String(data.get(field.key) ?? "").trim()]));
    const scope = target === "department" ? { site_ids: data.getAll("site_ids"), applies_to_all_sites: data.get("applies_to_all_sites") === "true" }
      : target === "category" ? { guidance: { pillar: String(data.get("pillar") ?? "cost") } }
      : target === "subcategory" ? { guidance: prompts }
      : target === "site" ? { short_code: String(data.get("short_code") ?? "").trim().toUpperCase() || (existing ? undefined : null), hr_names: data.getAll("hr_names").map(String), country: String(data.get("country") ?? "").trim() }
      : {};
    setBusy("save"); flash("");
    try {
      const response = existing
        ? await apiRequest(`/admin/configuration/master-data/${target}/${existing.id}`, { method: "PATCH", body: JSON.stringify({ name: data.get("name"), ...(data.has("code") ? { code: String(data.get("code")).trim() } : {}), ...scope }) })
        : await apiRequest(`/admin/configuration/master-data/${target}`, { method: "POST", body: JSON.stringify({ name: data.get("name"), code: data.get("code"), parent_id: parentId ?? null, site_ids: [], applies_to_all_sites: false, ...scope }) });
      if (!response.ok) return flash(await errorDetail(response, `${labels[target].singular} could not be saved.`), true);
      if (target === "site" && !existing) {
        // Straight on to its HR locations and grouping, the usual next step for a new site.
        const created = await response.json() as Item;
        flash(`${created.name} added. Add its HR locations or group existing sites into it.`);
        await load();
        setEditor({ mode: "edit", item: created });
        return;
      }
      flash(`${labels[target].singular} ${existing ? "updated" : "added"}.`);
      if (target === kind) setEditor(null); else if (existing) setEditingChild(null); else form.reset();
      await load();
    } catch { flash("Configuration is temporarily unavailable.", true); }
    finally { setBusy(""); }
  };

  const setActive = async (item: Item, isActive: boolean) => {
    setBusy(`toggle:${item.id}`); flash("");
    try {
      const response = await apiRequest(`/admin/configuration/master-data/${item.kind}/${item.id}`, { method: "PATCH", body: JSON.stringify({ is_active: isActive }) });
      if (!response.ok) return flash(await errorDetail(response, "Status could not be changed."), true);
      flash(`${labels[item.kind].singular} ${isActive ? "reactivated" : "deactivated"}.`);
      await load();
    } catch { flash("Configuration is temporarily unavailable.", true); }
    finally { setBusy(""); }
  };

  if (loading || !session) return <main className={shared.loading}>Loading administration</main>;

  const singular = labels[kind].singular;
  return <AdminShell session={session} active={config.route} title={labels[kind].plural} description={config.description}
    actions={<button type="button" className={shared.primary} onClick={() => setEditor({ mode: "create" })} disabled={kind === "department" && !sites.some((site) => site.is_active)}><Plus size={16} aria-hidden="true" />Add {lc(singular)}</button>}>
    {message || error ? <div className={styles.notices}>
      {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
      {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    </div> : null}

    <section className={styles.surface} aria-label={`${labels[kind].plural} register`}>
      {kind === "category" ? <div className={styles.pillarTabs} role="tablist" aria-label="SQDCP pillar">
        {[{ value: "", label: "All pillars" }, ...pillarOptions].map((option) => <button key={option.value || "all"} type="button" role="tab" aria-selected={pillarFilter === option.value} data-pillar={option.value || "all"} onClick={() => setPillarFilter(option.value)}>
          <span className={styles.pillarLetter} aria-hidden="true">{option.value ? option.label[0] : "∗"}</span>
          {option.label}
          <span className={styles.pillarCount}>{items.filter((item) => item.is_active && (!option.value || pillarOf(item) === option.value)).length}</span>
        </button>)}
      </div> : null}
      <div className={styles.toolbar}>
        <SearchField id={`${kind}-search`} label={`Search ${lc(labels[kind].plural)}`} value={query} onChange={setQuery} placeholder="Search name or code" resultCount={visible.length} />
        <div className={styles.toolbarFilters}>
          {kind === "department" ? <SelectField id="department-site-filter" name="site_filter" label="Site" value={siteFilter} onChange={setSiteFilter} options={[{ value: "", label: "All sites" }, ...sites.map((site) => ({ value: site.id, label: site.name }))]} /> : null}
          <StatusFilter value={status} onChange={setStatus} counts={counts} />
        </div>
      </div>
      {selectable && selectedVisible.length ? <div className={styles.bulkBar} role="region" aria-label={`Selected ${lc(labels[kind].plural)}`}>
        <strong>{selectedVisible.length} selected</strong>
        <div className={styles.actions}>
          {toActivate.length ? <button type="button" disabled={busy !== ""} onClick={() => void setActiveMany(toActivate, true)}><Power size={14} aria-hidden="true" />{busy === "bulk" ? "Working" : `Reactivate ${toActivate.length}`}</button> : null}
          {toDeactivate.length ? <button type="button" data-tone="danger" disabled={busy !== ""} onClick={() => setBulkDeactivating(true)}><Power size={14} aria-hidden="true" />Deactivate {toDeactivate.length}</button> : null}
          <button type="button" disabled={busy !== ""} onClick={() => setSelected(new Set())}>Clear selection</button>
        </div>
      </div> : null}
      {!loaded ? <p className={styles.empty}>Loading {lc(labels[kind].plural)}</p>
        : !items.length ? <div className={styles.empty}><p>{config.empty}</p></div>
        : <div className={styles.tableWrap}><table className={styles.table}>
          <thead><tr>
            {selectable ? <th scope="col" className={styles.check}>{visible.length ? <SelectAllBox checked={allVisibleSelected} indeterminate={someVisibleSelected} label={allVisibleSelected ? "Clear selection" : `Select all ${visible.length} ${lc(labels[kind].plural)} shown`} onChange={toggleAllVisible} /> : null}</th> : null}
            <th scope="col">Name</th><th scope="col">Code</th>
            {kind === "site" ? <th scope="col">Country</th> : null}
            {kind === "site" ? <th scope="col">Idea code</th> : null}
            {kind === "site" ? <th scope="col">Departments</th> : null}
            {kind === "department" ? <th scope="col">Available at</th> : null}
            {kind === "category" && !pillarFilter ? <th scope="col">SQDCP pillar</th> : null}
            {kind === "category" ? <th scope="col">Subcategories</th> : null}
            <th scope="col">Status</th><th scope="col"><span className={shared.srOnly}>Actions</span></th>
          </tr></thead>
          <tbody>{visible.map((item) => <tr key={item.id} data-inactive={!item.is_active} data-selected={selectable && selected.has(item.id)}>
            {selectable ? <td className={styles.check}><input type="checkbox" aria-label={`Select ${item.name}`} checked={selected.has(item.id)} onChange={() => toggleOne(item.id)} /></td> : null}
            <td><strong>{item.name}</strong>{item.guidance?.source === "hr" ? <> <span className={styles.code} title={`From the HR directory${item.guidance.hr_name && item.guidance.hr_name !== item.name ? `: ${String(item.guidance.hr_name)}` : ""}`}>HR</span></> : null}
              {kind === "site" && hrSummary(item) ? <small className={styles.hrSummary}>{hrSummary(item)}</small> : null}</td>
            <td><span className={styles.code}>{item.code}</span></td>
            {kind === "site" ? <td>{item.country ?? (item.is_active ? <span className={styles.missing}>Not set</span> : "—")}</td> : null}
            {kind === "site" ? <td><span className={styles.code}>{item.short_code ?? "—"}</span></td> : null}
            {kind === "site" ? <td className={styles.numeric}>{departmentsAtSite(item)}</td> : null}
            {kind === "department" ? <td className={styles.scope}>{scopeLabel(item)}</td> : null}
            {kind === "category" && !pillarFilter ? <td>{pillarLabel(pillarOf(item))}</td> : null}
            {kind === "category" ? <td className={styles.numeric}>{children(item).filter((child) => child.is_active).length}</td> : null}
            <td>{item.is_active ? <StatusPill tone="success">Active</StatusPill> : groupedInto(item) ? <StatusPill>Grouped into {groupedInto(item)}</StatusPill> : <StatusPill>Inactive</StatusPill>}</td>
            <td><div className={styles.actions}>
              {kind === "category" ? <button type="button" onClick={() => setEditor({ mode: "children", item })}>Subcategories</button> : null}
              {groupedInto(item) ? null : <button type="button" onClick={() => setEditor({ mode: "edit", item })}><Pencil size={14} aria-hidden="true" />Edit</button>}
              {groupedInto(item) ? null : item.is_active
                ? <button type="button" data-tone="danger" disabled={busy !== ""} onClick={() => setDeactivating(item)}><Power size={14} aria-hidden="true" />Deactivate</button>
                : <button type="button" disabled={busy !== ""} onClick={() => void setActive(item, true)}><Power size={14} aria-hidden="true" />Reactivate</button>}
            </div></td>
          </tr>)}</tbody>
        </table>
        {!visible.length ? <p className={styles.empty}>No {lc(labels[kind].plural)} match these filters.</p> : null}
        </div>}
      {loaded && items.length ? <p className={styles.footerNote}>Deactivated records stay on existing ideas but can no longer be chosen.</p> : null}
    </section>

    <SidePanel open={editor?.mode === "create" || editor?.mode === "edit"} onClose={() => setEditor(null)}
      title={editor?.mode === "edit" ? `Edit ${editor.item.name}` : `Add ${lc(singular)}`}
      description={editor?.mode === "edit" ? (kind === "site" || kind === "department" ? "Ideas, people and rules are linked to the record itself, so renaming or recoding it moves nothing." : "The code stays fixed so existing ideas and reports keep matching.") : "Codes identify records in reports and exports."}>
      {editor?.mode === "create" || editor?.mode === "edit"
        ? <>
          <RecordForm key={editor.mode === "edit" ? `${editor.item.id}-${(editor.item.hr_names ?? []).join("|")}` : `new-${pillarFilter}`} kind={kind} item={editor.mode === "edit" ? editor.item : undefined} defaultPillar={pillarFilter || "cost"} sites={sites.filter((site) => site.is_active)} busy={busy === "save"} onCancel={() => setEditor(null)} onSubmit={(event, item) => void save(event, kind, item)} />
          {kind === "site" && editor.mode === "edit" && editor.item.is_active ? <GroupSitesSection key={editor.item.id} site={editor.item} sites={sites} onDone={async (text, isError) => {
            flash(text, isError);
            const next = await load();
            const fresh = next?.site.find((site) => site.id === editor.item.id);
            if (fresh) setEditor({ mode: "edit", item: fresh });
          }} /> : null}
        </> : null}
    </SidePanel>

    <SidePanel open={editor?.mode === "children"} onClose={() => { setEditor(null); setEditingChild(null); }} title={editor?.mode === "children" ? `${editor.item.name} subcategories` : "Subcategories"} description={editor?.mode === "children" ? `${pillarLabel(pillarOf(editor.item))} pillar. Each subcategory carries the prompts contributors see when they pick it.` : undefined}>
      {editor?.mode === "children" ? <>
        {children(editor.item).length ? <ul className={styles.childList}>{children(editor.item).map((child) => <li key={child.id} data-inactive={!child.is_active} data-editing={editingChild === child.id}>
          {editingChild === child.id
            ? <RecordForm kind="subcategory" item={child} sites={[]} busy={busy === "save"} onCancel={() => setEditingChild(null)} onSubmit={(event, item) => void save(event, "subcategory", item)} />
            : <>
              <span className={styles.childText}><strong>{child.name}</strong>{child.guidance?.kpi ? <small>KPI: {String(child.guidance.kpi)}</small> : null}</span>
              <div className={styles.actions}>
                <button type="button" disabled={busy !== ""} onClick={() => setEditingChild(child.id)}><Pencil size={14} aria-hidden="true" />Edit</button>
                <button type="button" data-tone={child.is_active ? "danger" : undefined} disabled={busy !== ""} onClick={() => void setActive(child, !child.is_active)}>{child.is_active ? "Deactivate" : "Reactivate"}</button>
              </div>
            </>}
        </li>)}</ul> : <p className={shared.muted}>No subcategories yet.</p>}
        <details className={styles.addChild}>
          <summary><Plus size={15} aria-hidden="true" />Add subcategory</summary>
          <RecordForm kind="subcategory" sites={[]} busy={busy === "save"} onSubmit={(event) => void save(event, "subcategory", undefined, editor.item.id)} />
        </details>
      </> : null}
    </SidePanel>

    <ConfirmDialog open={Boolean(deactivating)} title={`Deactivate ${deactivating?.name ?? ""}?`} description="It stays on existing ideas and reports, but people can no longer choose it. You can reactivate it later." confirmLabel="Deactivate" busyLabel="Deactivating" busy={busy.startsWith("toggle")} onClose={() => setDeactivating(null)} onConfirm={async () => { if (deactivating) await setActive(deactivating, false); setDeactivating(null); }} />
    <ConfirmDialog open={bulkDeactivating} title={`Deactivate ${toDeactivate.length} ${lc(toDeactivate.length === 1 ? labels[kind].singular : labels[kind].plural)}?`} description="They stay on existing ideas and reports, but people can no longer choose them. You can reactivate them later." confirmLabel="Deactivate" busyLabel="Deactivating" busy={busy === "bulk"} onClose={() => setBulkDeactivating(false)} onConfirm={async () => { await setActiveMany(toDeactivate, false); setBulkDeactivating(false); }} />
  </AdminShell>;
}

function SelectAllBox({ checked, indeterminate, label, onChange }: { checked: boolean; indeterminate: boolean; label: string; onChange: () => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => { if (ref.current) ref.current.indeterminate = indeterminate; }, [indeterminate]);
  return <input ref={ref} type="checkbox" aria-label={label} checked={checked} onChange={onChange} />;
}

function RecordForm({ kind, item, sites, busy, onSubmit, onCancel, defaultPillar = "cost" }: { kind: Kind; item?: Item; sites: Item[]; busy: boolean; onSubmit: (event: FormEvent<HTMLFormElement>, item?: Item) => void; onCancel?: () => void; defaultPillar?: string }) {
  const [allSites, setAllSites] = useState(item?.applies_to_all_sites ?? false);
  const [siteIds, setSiteIds] = useState<string[]>(item?.site_ids ?? []);
  const [pillar, setPillar] = useState(item ? pillarOf(item) : defaultPillar);
  const singular = labels[kind].singular;
  const invalidScope = kind === "department" && !allSites && siteIds.length === 0;
  return <form className={styles.panelForm} onSubmit={(event) => onSubmit(event, item)}>
    <div className={shared.field}><label htmlFor={`${kind}-${item?.id ?? "new"}-name`}>{singular} name</label><input id={`${kind}-${item?.id ?? "new"}-name`} name="name" required minLength={2} defaultValue={item?.name}
      onBlur={item ? undefined : (event) => { const code = event.currentTarget.form?.elements.namedItem("code") as HTMLInputElement | null; if (code && !code.value) code.value = slugify(event.currentTarget.value); }} /></div>
    {item && kind !== "site" && kind !== "department"
      ? <div className={styles.readonly}><span>Code</span><code className={styles.code}>{item.code}</code></div>
      : <div className={shared.field}><label htmlFor={`${kind}-${item?.id ?? "new"}-code`}>Code</label><input id={`${kind}-${item?.id ?? "new"}-code`} name="code" required minLength={2} maxLength={80} pattern="[a-z0-9]+(?:_[a-z0-9]+)*" placeholder="e.g. quality_assurance" defaultValue={item?.code} /><small>Lowercase letters, numbers and underscores.{item ? " Changing it moves nothing: ideas, people and rules stay linked." : kind === "site" || kind === "department" ? "" : " It cannot be changed later."}</small></div>}
    {kind === "site" ? <div className={shared.field}><label htmlFor={`site-${item?.id ?? "new"}-country`}>Country</label><input id={`site-${item?.id ?? "new"}-country`} name="country" maxLength={80} list="site-countries" placeholder="e.g. India" defaultValue={item?.country ?? ""} /><datalist id="site-countries">{[...new Set(sites.map((site) => site.country).filter(Boolean))].map((country) => <option key={country} value={country ?? ""} />)}</datalist><small>Department heads set for a country apply to every site in it. The HR file has no country, so set it here.</small></div> : null}
    {kind === "site" ? <HrNamesField id={`site-${item?.id ?? "new"}-hr-name`} initial={item?.hr_names ?? []} /> : null}
    {kind === "site" ? <div className={shared.field}><label htmlFor={`site-${item?.id ?? "new"}-short-code`}>Idea code</label><input id={`site-${item?.id ?? "new"}-short-code`} name="short_code" required={Boolean(item)} minLength={2} maxLength={6} pattern="[A-Za-z0-9]{2,6}" placeholder="e.g. AHD" defaultValue={item?.short_code ?? ""} style={{ textTransform: "uppercase" }} /><small>2 to 6 letters or numbers, used in idea references such as IDEA-FY2627-{item?.short_code || "AHD"}-0001.{item ? " Ideas already raised keep their reference." : " Left blank, one is made from the name."}</small></div> : null}
    {kind === "category" ? <div className={shared.field}><SelectField id={`category-${item?.id ?? "new"}-pillar`} name="pillar" label="SQDCP pillar" value={pillar} onChange={setPillar} options={pillarOptions} /><small>Contributors see this category when they pick the pillar on an idea.</small></div> : null}
    {kind === "subcategory" ? <fieldset className={styles.prompts}>
      <legend>Prompts for contributors <span>optional</span></legend>
      {guidanceFields.map((field) => <div key={field.key} className={shared.field}>
        <label htmlFor={`${item?.id ?? "new"}-${field.key}`}>{field.label}</label>
        <textarea id={`${item?.id ?? "new"}-${field.key}`} name={field.key} rows={field.key === "kpi" || field.key === "title_template" ? 2 : 3} maxLength={400} placeholder={field.hint} defaultValue={String(item?.guidance?.[field.key] ?? "")} />
      </div>)}
    </fieldset> : null}
    {kind === "department" ? <fieldset className={styles.siteScope}>
      <legend>Available at</legend>
      <label data-selected={allSites}><input type="checkbox" name="applies_to_all_sites" value="true" checked={allSites} onChange={(event) => setAllSites(event.target.checked)} />All sites, including future ones</label>
      {!allSites ? sites.map((site) => <label key={site.id} data-selected={siteIds.includes(site.id)}><input type="checkbox" name="site_ids" value={site.id} checked={siteIds.includes(site.id)} onChange={(event) => setSiteIds((current) => event.target.checked ? [...current, site.id] : current.filter((id) => id !== site.id))} />{site.name}</label>) : null}
    </fieldset> : null}
    <div className={styles.panelFooter}>
      {onCancel ? <button type="button" className={styles.secondary} onClick={onCancel}>Cancel</button> : null}
      <button type="submit" className={shared.primary} disabled={busy || invalidScope}>{busy ? "Saving" : item ? "Save changes" : `Add ${lc(singular)}`}</button>
    </div>
  </form>;
}
