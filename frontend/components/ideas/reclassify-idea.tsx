"use client";

import { Tags } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Modal } from "@/components/ui/modal";
import { SelectField } from "@/components/ui/select-field";
import { apiRequest } from "@/lib/api";
import { ideaTypeOptions, pillarOptions, projectCategoryOptions } from "@/lib/approval-flow";
import styles from "./reclassify-idea.module.css";

export type ReclassifyState = {
  idea_type: string; project_category: string | null; project_subtype: string | null;
  site_id: string | null; department_id: string | null; category_id: string | null; subcategory_id: string | null;
};
type Item = { id: string; name: string; parent_id: string | null; site_ids: string[]; applies_to_all_sites: boolean; guidance?: Record<string, unknown> };
type Catalog = { sites: Item[]; departments: Item[]; categories: Item[]; subcategories: Item[]; capex_subtypes: Item[] };

const pillarName = (item: Item) => pillarOptions.find((option) => option.value === String(item.guidance?.pillar ?? "cost"))?.label ?? "Cost";
const atSite = (department: Item, siteId: string) => !siteId || department.applies_to_all_sites || department.site_ids.includes(siteId) || department.parent_id === siteId;

/** Workspace Admins correct an idea's type, site, department and category. Content stays the owner's. */
export function ReclassifyButton({ ideaId, current, onDone }: { ideaId: string; current: ReclassifyState; onDone: (message: string) => void }) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className={styles.trigger} onClick={() => setOpen(true)}><Tags size={16} aria-hidden="true" />Reclassify</button>
    {open ? <ReclassifyDialog ideaId={ideaId} current={current} onClose={() => setOpen(false)} onDone={(message) => { setOpen(false); onDone(message); }} /> : null}
  </>;
}

function ReclassifyDialog({ ideaId, current, onClose, onDone }: { ideaId: string; current: ReclassifyState; onClose: () => void; onDone: (message: string) => void }) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [form, setForm] = useState({
    idea_type: current.idea_type, project_category: current.project_category ?? "", project_subtype: current.project_subtype ?? "",
    site_id: current.site_id ?? "", department_id: current.department_id ?? "", category_id: current.category_id ?? "", subcategory_id: current.subcategory_id ?? "",
    reason: "",
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    void apiRequest("/ideas/submission-catalog").then(async (response) => {
      if (!active) return;
      if (response.ok) setCatalog(await response.json() as Catalog);
      else setError("The lists of sites and categories could not be loaded. Close and try again.");
    }).catch(() => { if (active) setError("TRANSPIRE could not be reached. Close and try again."); });
    return () => { active = false; };
  }, []);

  const departments = useMemo(() => (catalog?.departments ?? []).filter((item) => atSite(item, form.site_id)), [catalog, form.site_id]);
  const subcategories = useMemo(() => (catalog?.subcategories ?? []).filter((item) => item.parent_id === form.category_id), [catalog, form.category_id]);
  const project = form.idea_type === "project";
  const capex = project && form.project_category === "Capex Project";
  const unchanged = form.idea_type === current.idea_type
    && (project ? form.project_category : "") === (current.project_category ?? "")
    && (capex ? form.project_subtype : "") === (current.project_subtype ?? "")
    && form.site_id === (current.site_id ?? "") && form.department_id === (current.department_id ?? "")
    && form.category_id === (current.category_id ?? "") && form.subcategory_id === (current.subcategory_id ?? "");
  const ready = Boolean(catalog) && !unchanged && form.reason.trim().length >= 3
    && (!project || Boolean(form.project_category)) && (!capex || Boolean(form.project_subtype));

  const save = async () => {
    setBusy(true); setError("");
    try {
      const response = await apiRequest(`/ideas/${ideaId}/reclassify`, { method: "POST", body: JSON.stringify({
        idea_type: form.idea_type,
        project_category: project ? form.project_category || null : null,
        project_subtype: capex ? form.project_subtype || null : null,
        site_id: form.site_id || null, department_id: form.department_id || null,
        category_id: form.category_id || null, subcategory_id: form.subcategory_id || null,
        reason: form.reason.trim(),
      }) });
      const body = await response.json().catch(() => null) as { detail?: unknown; changes?: Array<{ field: string }> } | null;
      if (!response.ok) { setError(typeof body?.detail === "string" ? body.detail : "The idea could not be reclassified."); return; }
      const fields = (body?.changes ?? []).map((change) => change.field.toLocaleLowerCase()).join(", ");
      onDone(`Reclassified${fields ? `: ${fields}` : ""}. The owner has been told.`);
    } catch { setError("TRANSPIRE could not be reached. Try again."); }
    finally { setBusy(false); }
  };

  const options = (items: Item[], empty: string) => [{ value: "", label: empty }, ...items.map((item) => ({ value: item.id, label: item.name }))];
  return <Modal title="Reclassify idea" subtitle="Change how this idea is classified. Its content, figures and team stay as the owner wrote them." onClose={onClose}
    footer={<><button type="button" className={styles.secondary} onClick={onClose}>Cancel</button><button type="submit" form="reclassify-idea" className={styles.primary} disabled={busy || !ready}>{busy ? "Saving" : "Reclassify"}</button></>}>
    <form id="reclassify-idea" className={styles.panel} onSubmit={(event) => { event.preventDefault(); if (ready) void save(); }}>
      {error ? <p className={styles.error} role="alert">{error}</p> : null}
      <div className={styles.two}>
        <SelectField id="reclassify-type" name="idea_type" label="Idea type" value={form.idea_type} options={ideaTypeOptions} onChange={(value) => setForm({ ...form, idea_type: value })} />
        {project ? <SelectField id="reclassify-project-category" name="project_category" label="Project category" value={form.project_category} options={[{ value: "", label: "Choose" }, ...projectCategoryOptions]} onChange={(value) => setForm({ ...form, project_category: value, project_subtype: value === "Capex Project" ? form.project_subtype : "" })} /> : <span />}
      </div>
      {capex ? <SelectField id="reclassify-capex" name="project_subtype" label="CAPEX sub-category" value={form.project_subtype} options={[{ value: "", label: "Choose" }, ...(catalog?.capex_subtypes ?? []).map((item) => ({ value: item.name, label: item.name }))]} onChange={(value) => setForm({ ...form, project_subtype: value })} /> : null}
      <div className={styles.two}>
        <SelectField id="reclassify-site" name="site_id" label="Site" value={form.site_id} options={options(catalog?.sites ?? [], "Not set")} onChange={(value) => setForm({ ...form, site_id: value, department_id: (catalog?.departments ?? []).some((item) => item.id === form.department_id && atSite(item, value)) ? form.department_id : "" })} />
        <SelectField id="reclassify-department" name="department_id" label="Department" value={form.department_id} options={options(departments, "Not set")} disabled={!form.site_id} onChange={(value) => setForm({ ...form, department_id: value })} />
      </div>
      <div className={styles.two}>
        <SelectField id="reclassify-category" name="category_id" label="Category" value={form.category_id} options={[{ value: "", label: "Not set" }, ...(catalog?.categories ?? []).map((item) => ({ value: item.id, label: `${pillarName(item)} · ${item.name}` }))]} onChange={(value) => setForm({ ...form, category_id: value, subcategory_id: "" })} />
        <SelectField id="reclassify-subcategory" name="subcategory_id" label="Subcategory" value={form.subcategory_id} options={options(subcategories, "Not set")} disabled={!subcategories.length} onChange={(value) => setForm({ ...form, subcategory_id: value })} />
      </div>
      <label className={styles.field}><span>Why reclassify?</span><textarea rows={2} maxLength={500} required value={form.reason} placeholder="The work happens at the Bavla plant, not Corporate Office." onChange={(event) => setForm({ ...form, reason: event.target.value })} /></label>
      <p className={styles.note}>The owner gets an email with the change and your reason, and it is recorded in the audit log. The approval route doesn&rsquo;t change.</p>
    </form>
  </Modal>;
}
