"use client";

import { BellRing, CalendarClock, Check, Copy, Eye, Lock, Mail, Pencil, Plus, RotateCcw, Search, Sparkles, Trash2, Users, Workflow, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { SidePanel } from "@/components/admin/side-panel";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SelectField } from "@/components/ui/select-field";
import { StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { type ConditionField, conditionFieldLabels, ideaTypeOptions, pillarOptions, projectCategoryOptions } from "@/lib/approval-flow";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import styles from "./notifications.module.css";

type TypeSetting = { enabled: boolean; opt_out_allowed: boolean; subject: string; intro: string };
type TypeView = { key: string; group: string; label: string; description: string; audience: string; locked: boolean; default_opt_out_allowed: boolean; setting: TypeSetting; sent_30d: number; suppressed_30d: number };
type Reminders = { every_hours: number; max_reminders: number; escalate_to: "manager_then_admins" | "admins" | "none" };
type Filter = { field: ConditionField; operator: "is_any_of" | "is_none_of"; values: string[] };
type Include = "ideas_in_review" | "ideas_approved" | "projects_active" | "projects_done";
type Audience = "hod" | "reporting_manager" | "group" | "people" | "admins";
export type Rule = { id: string; name: string; enabled: boolean; trigger: "event" | "digest"; events: string[]; frequency: "daily" | "weekly"; weekday: number; hour: number; audience: Audience; group_id: string | null; membership_ids: string[]; include: Include[]; match: "all" | "any"; filters: Filter[] };
type Policy = { types: Record<string, TypeSetting>; reminders: Reminders; rules: Rule[] };
type Person = { membership_id: string; display_name: string; email: string };
type Centre = { types: TypeView[]; policy: Policy; placeholders: Record<string, string>; events: Record<string, string>; groups: Array<{ id: string; name: string }>; people: Person[] };
type Catalog = { sites: Array<{ id: string; name: string }>; departments: Array<{ id: string; name: string }>; categories: Array<{ id: string; name: string }> };
type Tab = "emails" | "rules" | "reminders";

const groupLabels: Record<string, { title: string; detail: string }> = {
  approvals: { title: "Approvals", detail: "To approvers and the people around a decision" },
  ideas: { title: "Ideas", detail: "To submitters, reviewers and supporters" },
  projects: { title: "Projects", detail: "Charters, teams and check-ins" },
  rules: { title: "Your rules", detail: "Sent by the rules on the Rules tab" },
  account: { title: "Account and security", detail: "Always sent. Nobody can turn these off." },
};
const audienceLabels: Record<Audience, { title: string; detail: string }> = {
  hod: { title: "Functional head (HoD) of the people involved", detail: "The HoD column of the HR file. Each HoD hears only about their own people." },
  reporting_manager: { title: "Reporting manager of the people involved", detail: "From the HR file. Each manager hears only about their own team." },
  group: { title: "A user group", detail: "Everyone in the group hears about everything in scope." },
  people: { title: "Named people", detail: "They hear about everything in scope." },
  admins: { title: "Workspace Admins", detail: "Every admin hears about everything in scope." },
};
const includeLabels: Record<Include, string> = { ideas_in_review: "Ideas in approval", ideas_approved: "Approved ideas", projects_active: "Projects under way", projects_done: "Completed projects" };
const weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const hourLabel = (hour: number) => `${String(hour).padStart(2, "0")}:00`;
const newId = () => Math.random().toString(36).slice(2, 14).padEnd(8, "0");

const presets: Array<{ title: string; detail: string; rule: Omit<Rule, "id"> }> = [
  { title: "Weekly HoD summary", detail: "Every Monday, each HoD gets their people's ideas and projects.", rule: { name: "HoD weekly summary", enabled: true, trigger: "digest", events: [], frequency: "weekly", weekday: 0, hour: 9, audience: "hod", group_id: null, membership_ids: [], include: ["ideas_in_review", "projects_active"], match: "all", filters: [] } },
  { title: "Tell the manager", detail: "The reporting manager hears when one of their people submits an idea.", rule: { name: "Manager: new ideas from my team", enabled: true, trigger: "event", events: ["idea_submitted"], frequency: "weekly", weekday: 0, hour: 9, audience: "reporting_manager", group_id: null, membership_ids: [], include: ["ideas_in_review"], match: "all", filters: [] } },
  { title: "Approved projects to a group", detail: "A user group hears whenever a Project is fully approved.", rule: { name: "Approved projects", enabled: true, trigger: "event", events: ["idea_approved"], frequency: "weekly", weekday: 0, hour: 9, audience: "group", group_id: null, membership_ids: [], include: ["ideas_approved"], match: "all", filters: [{ field: "idea_type", operator: "is_any_of", values: ["project"] }] } },
];

const errorText = async (response: Response, fallback: string) => {
  const body = await response.json().catch(() => null) as { detail?: unknown } | null;
  if (typeof body?.detail === "string") return body.detail;
  if (Array.isArray(body?.detail)) return String((body.detail[0] as { msg?: string })?.msg ?? fallback).replace(/^Value error, /, "");
  return fallback;
};

/** Which emails go out, what they say, reminder timing, and the workspace's own rules. */
export function NotificationsConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [centre, setCentre] = useState<Centre | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [saved, setSaved] = useState("");
  const [catalog, setCatalog] = useState<Catalog>({ sites: [], departments: [], categories: [] });
  const [tab, setTab] = useState<Tab>("emails");
  const [editing, setEditing] = useState<TypeView | null>(null);
  const [ruleDraft, setRuleDraft] = useState<Rule | null>(null);
  const [removing, setRemoving] = useState<Rule | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const accept = (next: Centre) => { setCentre(next); setPolicy(next.policy); setSaved(JSON.stringify(next.policy)); };

  const load = useCallback(async () => {
    try {
      const [response, catalogResponse] = await Promise.all([apiRequest("/admin/notifications"), apiRequest("/ideas/submission-catalog")]);
      if (response.status === 401) return router.replace("/sign-in");
      if (response.status === 403) return router.replace("/home");
      if (!response.ok) throw new Error();
      accept(await response.json() as Centre);
      if (catalogResponse.ok) setCatalog(await catalogResponse.json() as Catalog);
    } catch { setError("The notification settings couldn't be loaded. Retry in a moment."); }
  }, [router]);

  useEffect(() => { if (!session) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load, session]);

  const dirty = policy !== null && JSON.stringify(policy) !== saved;
  const save = async (next: Policy = policy as Policy) => {
    setBusy(true); setError(""); setMessage("");
    try {
      const response = await apiRequest("/admin/notifications", { method: "PUT", body: JSON.stringify(next) });
      if (!response.ok) return setError(await errorText(response, "The notification settings didn't save."));
      accept(await response.json() as Centre);
      setMessage("Notification settings saved. They apply to the next emails sent.");
    } catch { setError("The notification settings didn't save. Check the connection, then retry."); }
    finally { setBusy(false); }
  };

  const setting = (view: TypeView) => policy?.types[view.key] ?? view.setting;
  const setType = (key: string, patch: Partial<TypeSetting>) => setPolicy((current) => {
    if (!current || !centre) return current;
    const view = centre.types.find((item) => item.key === key);
    if (!view) return current;
    return { ...current, types: { ...current.types, [key]: { ...(current.types[key] ?? view.setting), ...patch } } };
  });

  const valueOptions = useMemo<Record<ConditionField, Array<{ value: string; label: string }>>>(() => ({
    idea_type: ideaTypeOptions,
    project_category: projectCategoryOptions,
    impacts: pillarOptions,
    site_id: catalog.sites.map((item) => ({ value: item.id, label: item.name })),
    department_id: catalog.departments.map((item) => ({ value: item.id, label: item.name })),
    category_id: catalog.categories.map((item) => ({ value: item.id, label: item.name })),
  }), [catalog]);

  if (loading || !session) return <main className={styles.loading}>Opening the notifications centre</main>;

  const grouped = Object.keys(groupLabels).map((group) => ({ group, items: (centre?.types ?? []).filter((item) => item.group === group) })).filter((entry) => entry.items.length);
  const offCount = (centre?.types ?? []).filter((item) => !item.locked && !setting(item).enabled).length;
  const rules = policy?.rules ?? [];

  return <AdminShell session={session} active="notification_centre" title="Notifications" description="Which emails TRANSPIRE sends, what they say, when reminders go out, and your own rules for who hears about what."
    actions={<div className={styles.saveBar}>
      {dirty ? <StatusPill tone="warning">Unsaved changes</StatusPill> : centre ? <span className={styles.savedNote}><Check size={14} aria-hidden="true" />Saved</span> : null}
      {dirty ? <button type="button" className={styles.secondary} disabled={busy} onClick={() => centre && setPolicy(JSON.parse(saved) as Policy)}><RotateCcw size={15} aria-hidden="true" />Discard</button> : null}
      <button type="button" className={styles.primary} disabled={!dirty || busy} onClick={() => void save()}>{busy ? "Saving" : "Save changes"}</button>
    </div>}>
    {message || error ? <div className={styles.notices}>
      {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
      {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    </div> : null}

    {!centre || !policy ? <p className={styles.muted}>Loading notification settings</p> : <>
      <div className={styles.tabs} role="tablist" aria-label="Notification settings">
        {([["emails", "Emails", Mail, offCount ? `${offCount} off` : `${centre.types.length}`], ["rules", "Rules", Workflow, `${rules.length}`], ["reminders", "Reminders", CalendarClock, `every ${policy.reminders.every_hours}h`]] as const).map(([key, label, Icon, meta]) =>
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}><Icon size={16} aria-hidden="true" />{label}<span>{meta}</span></button>)}
      </div>

      {tab === "emails" ? <div className={styles.groups}>
        {grouped.map(({ group, items }) => <section key={group} className={styles.group} aria-labelledby={`group-${group}`}>
          <header><h2 id={`group-${group}`}>{groupLabels[group].title}</h2><p>{groupLabels[group].detail}</p></header>
          <ul className={styles.typeList}>{items.map((view) => {
            const current = setting(view);
            const customised = Boolean(current.subject.trim() || current.intro.trim());
            return <li key={view.key} data-off={!view.locked && !current.enabled}>
              <div className={styles.typeMain}>
                <strong>{view.label}{view.locked ? <Lock size={13} aria-label="Always sent" /> : null}{customised ? <span className={styles.tag}>Custom wording</span> : null}</strong>
                <small>{view.description}</small>
                <span className={styles.typeMeta}><Users size={13} aria-hidden="true" />{view.audience}{view.sent_30d || view.suppressed_30d ? <> · {view.sent_30d} sent{view.suppressed_30d ? `, ${view.suppressed_30d} held back` : ""} in 30 days</> : null}</span>
              </div>
              <div className={styles.typeControls}>
                <Switch label="Send" checked={view.locked || current.enabled} disabled={view.locked} onChange={(value) => setType(view.key, { enabled: value })} />
                <Switch label="People can turn off" checked={!view.locked && current.opt_out_allowed} disabled={view.locked || !current.enabled} onChange={(value) => setType(view.key, { opt_out_allowed: value })} />
                <button type="button" className={styles.linkButton} onClick={() => setEditing(view)}><Pencil size={14} aria-hidden="true" />Wording</button>
              </div>
            </li>;
          })}</ul>
        </section>)}
      </div> : null}

      {tab === "reminders" ? <section className={styles.panelCard} aria-labelledby="reminders-title">
        <header><h2 id="reminders-title"><BellRing size={17} aria-hidden="true" />Overdue approvals</h2><p>When an approver goes past the step&apos;s response time.</p></header>
        <div className={styles.reminderGrid}>
          <label className={styles.field}><span>Remind every</span><div className={styles.unit}><input type="number" min={4} max={168} value={policy.reminders.every_hours} onChange={(event) => setPolicy({ ...policy, reminders: { ...policy.reminders, every_hours: Number(event.target.value) } })} /><em>hours</em></div></label>
          <label className={styles.field}><span>Reminders before escalating</span><div className={styles.unit}><input type="number" min={1} max={10} value={policy.reminders.max_reminders} onChange={(event) => setPolicy({ ...policy, reminders: { ...policy.reminders, max_reminders: Number(event.target.value) } })} /><em>at most</em></div></label>
        </div>
        <fieldset className={styles.choices}>
          <legend>With the last reminder, escalate to</legend>
          {([["manager_then_admins", "The approver's reporting manager", "From the HR file; the Workspace Admins when no manager is known."], ["admins", "The Workspace Admins", "Up to five admins."], ["none", "Nobody", "Only the approver is reminded."]] as const).map(([value, title, detail]) =>
            <label key={value} data-checked={policy.reminders.escalate_to === value}><input type="radio" name="escalate_to" checked={policy.reminders.escalate_to === value} onChange={() => setPolicy({ ...policy, reminders: { ...policy.reminders, escalate_to: value } })} /><span><strong>{title}</strong><small>{detail}</small></span></label>)}
        </fieldset>
        <p className={styles.timeline}>At the due time, then every {policy.reminders.every_hours} hours: {Array.from({ length: Math.min(policy.reminders.max_reminders, 10) }, (_, index) => `reminder ${index + 1}${index === 0 ? ` (due)` : ` (+${index * policy.reminders.every_hours}h)`}`).join(" → ")}{policy.reminders.escalate_to !== "none" ? " → escalation" : ""}.</p>
      </section> : null}

      {tab === "rules" ? <div className={styles.rules}>
        <p className={styles.rulesLead}>Rules send extra emails to the people who should know, worked out from the HR file each time: for example, each head of department gets a weekly list of what their people are working on.</p>
        {rules.length ? <ul className={styles.ruleList}>{rules.map((rule) => <li key={rule.id} data-off={!rule.enabled}>
          <div>
            <strong>{rule.name}</strong>
            <small>{describeRule(rule, centre, valueOptions)}</small>
          </div>
          <div className={styles.typeControls}>
            <Switch label="On" checked={rule.enabled} onChange={(value) => setPolicy({ ...policy, rules: rules.map((item) => item.id === rule.id ? { ...item, enabled: value } : item) })} />
            <button type="button" className={styles.linkButton} onClick={() => setRuleDraft(structuredClone(rule))}><Pencil size={14} aria-hidden="true" />Edit</button>
            <button type="button" className={styles.linkButton} onClick={() => setRuleDraft({ ...structuredClone(rule), id: newId(), name: `${rule.name} (copy)` })} aria-label={`Copy ${rule.name}`}><Copy size={14} aria-hidden="true" /></button>
            <button type="button" className={styles.linkButton} data-tone="danger" onClick={() => setRemoving(rule)} aria-label={`Remove ${rule.name}`}><Trash2 size={14} aria-hidden="true" /></button>
          </div>
        </li>)}</ul> : null}
        <div className={styles.presets}>
          {presets.map((preset) => <button key={preset.title} type="button" onClick={() => setRuleDraft({ ...structuredClone(preset.rule), id: newId() })}><Sparkles size={16} aria-hidden="true" /><span><strong>{preset.title}</strong><small>{preset.detail}</small></span></button>)}
          <button type="button" onClick={() => setRuleDraft({ ...structuredClone(presets[0].rule), id: newId(), name: "" })}><Plus size={16} aria-hidden="true" /><span><strong>Start from scratch</strong><small>Choose when, who and what.</small></span></button>
        </div>
      </div> : null}
    </>}

    <SidePanel open={Boolean(editing)} onClose={() => setEditing(null)} title={editing ? `${editing.label}: wording` : "Wording"} description="Leave a box empty to keep TRANSPIRE's wording. The rest of the email (details and buttons) stays as it is.">
      {editing && centre ? <WordingEditor key={editing.key} view={editing} value={setting(editing)} placeholders={centre.placeholders} onChange={(patch) => setType(editing.key, patch)} onDone={() => setEditing(null)} /> : null}
    </SidePanel>

    <SidePanel open={Boolean(ruleDraft)} onClose={() => setRuleDraft(null)} title={ruleDraft && rules.some((rule) => rule.id === ruleDraft.id) ? "Edit rule" : "New rule"} description="Rules run every 15 minutes. Digests go out once at the chosen hour (India time).">
      {ruleDraft && centre && policy ? <RuleEditor rule={ruleDraft} centre={centre} options={valueOptions} onChange={setRuleDraft} onCancel={() => setRuleDraft(null)}
        onSave={() => { const exists = rules.some((rule) => rule.id === ruleDraft.id); const next = { ...policy, rules: exists ? rules.map((rule) => rule.id === ruleDraft.id ? ruleDraft : rule) : [...rules, ruleDraft] }; setPolicy(next); setRuleDraft(null); void save(next); }} />
        : null}
    </SidePanel>

    <ConfirmDialog open={Boolean(removing)} title={`Remove “${removing?.name ?? ""}”?`} description="No more emails go out for this rule. Emails already sent stay sent." confirmLabel="Remove rule" busyLabel="Removing" busy={busy} onClose={() => setRemoving(null)}
      onConfirm={async () => { if (!removing || !policy) return; const next = { ...policy, rules: rules.filter((rule) => rule.id !== removing.id) }; setPolicy(next); setRemoving(null); await save(next); }} />
  </AdminShell>;
}

function describeRule(rule: Rule, centre: Centre, options: Record<ConditionField, Array<{ value: string; label: string }>>) {
  const when = rule.trigger === "digest"
    ? `${rule.frequency === "daily" ? "Every day" : `Every ${weekdays[rule.weekday]}`} at ${hourLabel(rule.hour)}: ${rule.include.map((item) => includeLabels[item].toLowerCase()).join(", ")}`
    : `When ${rule.events.map((event) => (centre.events[event] ?? event).replace(/^An? /, "").toLowerCase()).join(" or ")}`;
  const who = rule.audience === "group" ? `to ${centre.groups.find((group) => group.id === rule.group_id)?.name ?? "a user group"}` : rule.audience === "people" ? `to ${rule.membership_ids.length} named ${rule.membership_ids.length === 1 ? "person" : "people"}` : `to ${audienceLabels[rule.audience].title.split(" of ")[0].toLowerCase()}`;
  const scope = rule.filters.length ? ` · only ${rule.filters.map((filter) => `${conditionFieldLabels[filter.field].toLowerCase()} ${filter.operator === "is_none_of" ? "not " : ""}${filter.values.map((value) => options[filter.field].find((option) => option.value === value)?.label ?? value).join("/")}`).join(rule.match === "any" ? " or " : " and ")}` : "";
  return `${when} · ${who}${scope}`;
}

function Switch({ label, checked, disabled = false, onChange }: { label: string; checked: boolean; disabled?: boolean; onChange: (value: boolean) => void }) {
  return <label className={styles.switch} data-disabled={disabled}>
    <input type="checkbox" role="switch" checked={checked} disabled={disabled} onChange={(event) => onChange(event.target.checked)} />
    <span aria-hidden="true" /><em>{label}</em>
  </label>;
}

function WordingEditor({ view, value, placeholders, onChange, onDone }: { view: TypeView; value: TypeSetting; placeholders: Record<string, string>; onChange: (patch: Partial<TypeSetting>) => void; onDone: () => void }) {
  const [preview, setPreview] = useState<{ subject: string; html_body: string } | null>(null);
  const [failed, setFailed] = useState(false);
  const [focus, setFocus] = useState<"subject" | "intro">("intro");

  useEffect(() => {
    const timer = window.setTimeout(async () => {
      const response = await apiRequest("/admin/notifications/preview", { method: "POST", body: JSON.stringify({ template_key: view.key, subject: value.subject, intro: value.intro }) }).catch(() => null);
      if (response?.ok) { setPreview(await response.json() as { subject: string; html_body: string }); setFailed(false); } else setFailed(true);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [value.intro, value.subject, view.key]);

  const insert = (word: string) => onChange({ [focus]: `${value[focus]}${value[focus] && !value[focus].endsWith(" ") ? " " : ""}{${word}}` });
  return <div className={styles.wording}>
    <label className={styles.field}><span>Subject</span><input value={value.subject} maxLength={200} placeholder={preview && !value.subject ? preview.subject : "TRANSPIRE's subject"} onFocus={() => setFocus("subject")} onChange={(event) => onChange({ subject: event.target.value })} /></label>
    <label className={styles.field}><span>Opening paragraph</span><textarea rows={4} value={value.intro} maxLength={1000} placeholder="TRANSPIRE's opening, e.g. “Hi Avery, Jordan submitted an idea …”" onFocus={() => setFocus("intro")} onChange={(event) => onChange({ intro: event.target.value })} /></label>
    <div className={styles.placeholders}><span>Insert into the {focus === "subject" ? "subject" : "opening"}:</span>{Object.entries(placeholders).map(([word, hint]) => <button key={word} type="button" title={hint} onClick={() => insert(word)}>{`{${word}}`}</button>)}</div>
    <div className={styles.preview}>
      <p><Eye size={14} aria-hidden="true" />Preview with sample data{preview ? <> · <strong>{preview.subject}</strong></> : null}</p>
      {failed ? <p className={styles.muted}>The preview is unavailable right now.</p> : preview ? <iframe title={`${view.label} preview`} srcDoc={preview.html_body} sandbox="allow-same-origin" /> : <p className={styles.muted}>Rendering…</p>}
    </div>
    <div className={styles.panelFooter}>
      <button type="button" className={styles.secondary} disabled={!value.subject && !value.intro} onClick={() => onChange({ subject: "", intro: "" })}><RotateCcw size={14} aria-hidden="true" />Use TRANSPIRE&apos;s wording</button>
      <button type="button" className={styles.primary} onClick={onDone}>Done</button>
    </div>
  </div>;
}

function RuleEditor({ rule, centre, options, onChange, onCancel, onSave }: { rule: Rule; centre: Centre; options: Record<ConditionField, Array<{ value: string; label: string }>>; onChange: (rule: Rule) => void; onCancel: () => void; onSave: () => void }) {
  const set = (patch: Partial<Rule>) => onChange({ ...rule, ...patch });
  const [audience, setAudience] = useState<Array<{ name: string; email: string; items: number | null }> | null>(null);
  const [checking, setChecking] = useState(false);
  const [people, setPeople] = useState<Person[]>(centre.people);
  const problems = [
    rule.name.trim().length < 2 ? "Name the rule." : "",
    rule.trigger === "event" && !rule.events.length ? "Choose at least one event." : "",
    rule.trigger === "digest" && !rule.include.length ? "Choose what the digest lists." : "",
    rule.audience === "group" && !rule.group_id ? "Choose a user group." : "",
    rule.audience === "people" && !rule.membership_ids.length ? "Add at least one person." : "",
    rule.filters.some((filter) => !filter.values.length) ? "Pick values for each filter, or remove it." : "",
  ].filter(Boolean);
  const toggle = <T,>(list: T[], value: T) => list.includes(value) ? list.filter((item) => item !== value) : [...list, value];

  const check = async () => {
    setChecking(true);
    const response = await apiRequest("/admin/notifications/rules/preview", { method: "POST", body: JSON.stringify(rule) }).catch(() => null);
    setAudience(response?.ok ? await response.json() as Array<{ name: string; email: string; items: number | null }> : []);
    setChecking(false);
  };

  return <div className={styles.ruleEditor}>
    <label className={styles.field}><span>Rule name</span><input value={rule.name} maxLength={120} placeholder="e.g. HoD weekly summary" onChange={(event) => set({ name: event.target.value })} /></label>

    <fieldset className={styles.block}><legend>When</legend>
      <div className={styles.segmented} role="radiogroup" aria-label="When">
        <button type="button" role="radio" aria-checked={rule.trigger === "digest"} onClick={() => set({ trigger: "digest" })}>On a schedule (digest)</button>
        <button type="button" role="radio" aria-checked={rule.trigger === "event"} onClick={() => set({ trigger: "event" })}>When something happens</button>
      </div>
      {rule.trigger === "digest" ? <>
        <div className={styles.inline}>
          <SelectField id="rule-frequency" name="frequency" label="How often" value={rule.frequency} onChange={(value) => set({ frequency: value as Rule["frequency"] })} options={[{ value: "weekly", label: "Weekly" }, { value: "daily", label: "Daily" }]} />
          {rule.frequency === "weekly" ? <SelectField id="rule-weekday" name="weekday" label="Day" value={String(rule.weekday)} onChange={(value) => set({ weekday: Number(value) })} options={weekdays.map((day, index) => ({ value: String(index), label: day }))} /> : null}
          <SelectField id="rule-hour" name="hour" label="At (India time)" value={String(rule.hour)} onChange={(value) => set({ hour: Number(value) })} options={Array.from({ length: 24 }, (_, hour) => ({ value: String(hour), label: hourLabel(hour) }))} />
        </div>
        <div className={styles.checks} role="group" aria-label="What the digest lists">{(Object.keys(includeLabels) as Include[]).map((key) => <label key={key}><input type="checkbox" checked={rule.include.includes(key)} onChange={() => set({ include: toggle(rule.include, key) })} />{includeLabels[key]}</label>)}</div>
      </> : <div className={styles.checks} role="group" aria-label="Events">{Object.entries(centre.events).map(([key, label]) => <label key={key}><input type="checkbox" checked={rule.events.includes(key)} onChange={() => set({ events: toggle(rule.events, key) })} />{label}</label>)}</div>}
    </fieldset>

    <fieldset className={styles.block}><legend>Who gets it</legend>
      <div className={styles.choices}>{(Object.keys(audienceLabels) as Audience[]).map((key) => <label key={key} data-checked={rule.audience === key}><input type="radio" name="audience" checked={rule.audience === key} onChange={() => set({ audience: key })} /><span><strong>{audienceLabels[key].title}</strong><small>{audienceLabels[key].detail}</small></span></label>)}</div>
      {rule.audience === "group" ? <SelectField id="rule-group" name="group_id" label="User group" value={rule.group_id ?? ""} onChange={(value) => set({ group_id: value || null })} options={[{ value: "", label: "Choose a group" }, ...centre.groups.map((group) => ({ value: group.id, label: group.name }))]} /> : null}
      {rule.audience === "people" ? <PeoplePicker chosen={rule.membership_ids.map((id) => people.find((person) => person.membership_id === id) ?? { membership_id: id, display_name: "Chosen person", email: "" })} onAdd={(person) => { setPeople((current) => [...current.filter((item) => item.membership_id !== person.membership_id), person]); set({ membership_ids: [...new Set([...rule.membership_ids, person.membership_id])] }); }} onRemove={(id) => set({ membership_ids: rule.membership_ids.filter((value) => value !== id) })} /> : null}
    </fieldset>

    <fieldset className={styles.block}><legend>Only for <span>optional</span></legend>
      {rule.filters.length > 1 ? <div className={styles.segmented} role="radiogroup" aria-label="How filters combine">
        <button type="button" role="radio" aria-checked={rule.match === "all"} onClick={() => set({ match: "all" })}>All filters match</button>
        <button type="button" role="radio" aria-checked={rule.match === "any"} onClick={() => set({ match: "any" })}>Any filter matches</button>
      </div> : null}
      {rule.filters.map((filter, index) => <div key={index} className={styles.filter}>
        <div className={styles.inline}>
          <SelectField id={`filter-${index}-field`} name={`filter_${index}_field`} label="Field" value={filter.field} onChange={(value) => set({ filters: rule.filters.map((item, position) => position === index ? { ...item, field: value as ConditionField, values: [] } : item) })} options={(Object.keys(conditionFieldLabels) as ConditionField[]).map((field) => ({ value: field, label: conditionFieldLabels[field] }))} />
          <SelectField id={`filter-${index}-op`} name={`filter_${index}_op`} label="Compare" value={filter.operator} onChange={(value) => set({ filters: rule.filters.map((item, position) => position === index ? { ...item, operator: value as Filter["operator"] } : item) })} options={[{ value: "is_any_of", label: "is any of" }, { value: "is_none_of", label: "is none of" }]} />
          <button type="button" className={styles.iconButton} aria-label={`Remove filter ${index + 1}`} onClick={() => set({ filters: rule.filters.filter((_, position) => position !== index) })}><X size={15} aria-hidden="true" /></button>
        </div>
        <div className={styles.chips}>{options[filter.field].map((option) => <button key={option.value} type="button" aria-pressed={filter.values.includes(option.value)} onClick={() => set({ filters: rule.filters.map((item, position) => position === index ? { ...item, values: toggle(item.values, option.value) } : item) })}>{option.label}</button>)}</div>
      </div>)}
      {rule.filters.length < 10 ? <button type="button" className={styles.secondary} onClick={() => set({ filters: [...rule.filters, { field: "impacts", operator: "is_any_of", values: [] }] })}><Plus size={15} aria-hidden="true" />Add filter</button> : null}
    </fieldset>

    <div className={styles.block}>
      <button type="button" className={styles.secondary} disabled={checking || problems.length > 0} onClick={() => void check()}><Search size={15} aria-hidden="true" />{checking ? "Checking" : "Who would get this now?"}</button>
      {audience ? audience.length ? <ul className={styles.audience}>{audience.slice(0, 30).map((person) => <li key={person.email}><span>{person.name}</span><small>{person.items === null ? person.email : `${person.items} item${person.items === 1 ? "" : "s"}`}</small></li>)}{audience.length > 30 ? <li><small>and {audience.length - 30} more</small></li> : null}</ul> : <p className={styles.muted}>Nobody, right now. Check the HR file has HoDs and managers, or widen the filters.</p> : null}
    </div>

    {problems.length ? <p className={styles.problem}>{problems[0]}</p> : null}
    <div className={styles.panelFooter}>
      <button type="button" className={styles.secondary} onClick={onCancel}>Cancel</button>
      <button type="button" className={styles.primary} disabled={problems.length > 0} onClick={onSave}>Save rule</button>
    </div>
  </div>;
}

function PeoplePicker({ chosen, onAdd, onRemove }: { chosen: Person[]; onAdd: (person: Person) => void; onRemove: (id: string) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Person[]>([]);
  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) return;
    const timer = window.setTimeout(async () => {
      const response = await apiRequest(`/admin/configuration/workflows/assignees?query=${encodeURIComponent(term)}`).catch(() => null);
      setResults(response?.ok ? (await response.json() as Person[]).slice(0, 8) : []);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query]);
  return <div className={styles.people}>
    {chosen.length ? <ul className={styles.chosen}>{chosen.map((person) => <li key={person.membership_id}><span>{person.display_name}</span><button type="button" aria-label={`Remove ${person.display_name}`} onClick={() => onRemove(person.membership_id)}><X size={13} aria-hidden="true" /></button></li>)}</ul> : null}
    <label className={styles.field}><span>Add a person</span><input value={query} placeholder="Name or email" onChange={(event) => setQuery(event.target.value)} /></label>
    {query.trim().length >= 2 && results.length ? <ul className={styles.results}>{results.map((person) => <li key={person.membership_id}><button type="button" onClick={() => { onAdd(person); setQuery(""); setResults([]); }}><strong>{person.display_name}</strong><small>{person.email}</small></button></li>)}</ul> : null}
  </div>;
}
