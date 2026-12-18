"use client";

import { isWorkspaceAdmin, roleNames } from "@/lib/roles";
import { ArrowRight, BellRing, Camera, Check, ChevronDown, Eye, Lock, LogOut, Mail, Pencil, Trash2, UserRound } from "lucide-react";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { AuditLog } from "@/app/audit/audit-workspace";
import { Contribution, ProfileHeader, Recognition, type Profile as PublicView } from "@/app/people/[userId]/public-profile";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { IdeaStatusPill } from "@/components/ui/idea-status";
import { ProfileAvatar } from "@/components/app/profile-avatar";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SelectField } from "@/components/ui/select-field";
import { SectionCard } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import styles from "./profile.module.css";

type Settings = { email_idea_updates: boolean; email_approval_updates: boolean; email_opt_outs?: string[]; compact_lists: boolean; show_savings_on_profile?: boolean; timezone: string };
type EmailChoice = { key: string; group: string; label: string; description: string; can_turn_off: boolean; receiving: boolean };
const emailGroups: Record<string, string> = { approvals: "Approvals", ideas: "Ideas", projects: "Projects" };
type Profile = { display_name: string; email: string; tenant_name: string; roles: string[]; settings: Settings; contributions: Array<{ date: string; count: number }>; total_ideas: number; submitted_ideas: number; has_photo: boolean; avatar_updated_at: string | null;
  site_id: string | null; department_id: string | null; org_source: string; hr_managed?: boolean; name_from_hr?: boolean;
  sites: OrgOption[]; departments: OrgOption[] };
type OrgOption = { id: string; name: string; site_ids: string[]; applies_to_all_sites: boolean };
type Tab = "profile" | "settings" | "activity";
type Work = { idea_id: string; reference: string; title: string; status: string; role: "owner" | "team" | "endorser"; project_id: string | null; project_reference: string | null; project_status: string | null; updated_at: string };
type Overview = { savings_lakhs: number | null; savings_public: boolean; drafts: number; endorsement_requests: number; join_requests: number; endorsements_given: number; last_signed_in_at: string | null; work: Work[] };
type WorkFilter = "all" | "owner" | "team" | "endorser" | "drafts";
/** What the person can change; it saves itself a moment after each change. */
type Draft = { name: string; settings: Settings; site_id: string | null; department_id: string | null };

const timezones = [
  { value: "Asia/Kolkata", label: "India", description: "Asia / Kolkata" },
  { value: "UTC", label: "Coordinated Universal Time", description: "UTC" },
  { value: "Europe/London", label: "United Kingdom", description: "Europe / London" },
  { value: "America/New_York", label: "US Eastern", description: "America / New York" },
  { value: "Asia/Singapore", label: "Singapore", description: "Asia / Singapore" },
];

export function ProfileWorkspace() {
  const router = useRouter();
  const { session, loading: sessionLoading } = useSession();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [saveState, setSaveState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const savedKey = useRef("");
  const [busy, setBusy] = useState<"" | "photo" | "signout">("");
  const [notice, setNotice] = useState<{ tone: "success" | "error"; text: string } | null>(null);
  const [emails, setEmails] = useState<EmailChoice[]>([]);
  const [tab, setTab] = useState<Tab>("profile");
  const [previewing, setPreviewing] = useState(false);
  const [publicView, setPublicView] = useState<PublicView | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [workFilter, setWorkFilter] = useState<WorkFilter>("all");
  const [openEmails, setOpenEmails] = useState("");

  // The tab lives in the address (?tab=settings#privacy) so links and Back work.
  useEffect(() => {
    const read = () => {
      const wanted = new URLSearchParams(window.location.search).get("tab");
      setTab(wanted === "settings" || wanted === "activity" ? wanted : "profile");
      const anchor = window.location.hash.slice(1);
      if (anchor) window.setTimeout(() => document.getElementById(anchor)?.scrollIntoView({ block: "start" }), 120);
    };
    read();
    window.addEventListener("popstate", read);
    return () => window.removeEventListener("popstate", read);
  }, []);
  const openTab = (next: Tab) => {
    setTab(next);
    if (next !== "profile") setPreviewing(false);
    const url = new URL(window.location.href);
    if (next === "profile") url.searchParams.delete("tab"); else url.searchParams.set("tab", next);
    url.hash = "";
    window.history.pushState(null, "", url);
  };

  const loadProfileTab = useCallback(() => {
    if (!session) return;
    apiRequest(`/people/${session.user.id}`).then(async (response) => { if (response.ok) setPublicView(await response.json() as PublicView); }).catch(() => undefined);
    apiRequest("/profile/overview").then(async (response) => { if (response.ok) setOverview(await response.json() as Overview); }).catch(() => undefined);
  }, [session]);
  // Fresh each time the Profile tab opens, so a changed setting shows straight away.
  useEffect(() => {
    if (tab !== "profile") return;
    const timer = window.setTimeout(loadProfileTab, 0);
    return () => window.clearTimeout(timer);
  }, [loadProfileTab, tab]);

  useEffect(() => {
    if (!session) return;
    apiRequest("/profile").then(async (response) => {
      if (!response.ok) throw new Error("Profile could not be loaded.");
      const payload = await response.json() as Profile;
      const loaded = { name: payload.display_name, settings: payload.settings, site_id: payload.site_id, department_id: payload.department_id };
      savedKey.current = JSON.stringify(loaded);
      setProfile(payload); setDraft(loaded);
    }).catch((error: Error) => setNotice({ tone: "error", text: error.message }));
    apiRequest("/profile/emails").then(async (response) => { if (response.ok) setEmails(await response.json() as EmailChoice[]); }).catch(() => undefined);
  }, [session]);


  // Auto-save: every change is sent a moment after the person stops typing.
  useEffect(() => {
    if (!draft) return;
    const key = JSON.stringify(draft);
    if (key === savedKey.current || draft.name.trim().length < 2) return;
    const timer = window.setTimeout(async () => {
      setSaveState("saving");
      try {
        const response = await apiRequest("/profile", { method: "PATCH", body: JSON.stringify({ display_name: draft.name.trim(), settings: draft.settings, site_id: draft.site_id, department_id: draft.department_id }) });
        const body = await response.json().catch(() => null) as Profile | { detail?: string } | null;
        if (!response.ok) throw new Error(typeof (body as { detail?: unknown } | null)?.detail === "string" ? (body as { detail: string }).detail : "Your changes couldn't be saved. Try again.");
        const updated = body as Profile;
        savedKey.current = key;
        setProfile(updated);
        setSaveState("saved");
        window.dispatchEvent(new CustomEvent("transpire:profile-updated", { detail: { displayName: updated.display_name } }));
      } catch (error) { setSaveState("error"); setNotice({ tone: "error", text: error instanceof Error ? error.message : "Your changes couldn't be saved." }); }
    }, 700);
    return () => window.clearTimeout(timer);
  }, [draft]);

  const change = (patch: Partial<Draft>) => setDraft((current) => current ? { ...current, ...patch } : current);

  const signOut = async () => { setBusy("signout"); try { await apiRequest("/auth/logout", { method: "POST" }); } finally { router.replace("/sign-in"); } };

  const uploadPhoto = async (file: File | undefined) => {
    if (!file) return;
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 2 * 1024 * 1024) {
      setNotice({ tone: "error", text: "Choose a JPEG, PNG, or WebP image smaller than 2 MB." }); return;
    }
    setBusy("photo"); setNotice(null);
    try {
      const response = await apiRequest("/profile/photo", { method: "PUT", headers: { "Content-Type": file.type }, body: file });
      const body = await response.json().catch(() => null) as { detail?: string; avatar_updated_at?: string } | null;
      if (!response.ok) throw new Error(body?.detail ?? "The profile photo could not be uploaded.");
      setProfile((current) => current ? { ...current, has_photo: true, avatar_updated_at: body?.avatar_updated_at ?? new Date().toISOString() } : current);
      window.dispatchEvent(new Event("transpire:profile-photo-updated"));
      setNotice({ tone: "success", text: "Profile photo updated." });
    } catch (error) { setNotice({ tone: "error", text: error instanceof Error ? error.message : "The profile photo could not be uploaded." }); }
    finally { setBusy(""); }
  };

  const removePhoto = async () => {
    setBusy("photo"); setNotice(null);
    try {
      const response = await apiRequest("/profile/photo", { method: "DELETE" });
      if (!response.ok) throw new Error("The profile photo could not be removed.");
      setProfile((current) => current ? { ...current, has_photo: false, avatar_updated_at: null } : current);
      window.dispatchEvent(new Event("transpire:profile-photo-updated"));
      setNotice({ tone: "success", text: "Profile photo removed." });
    } catch (error) { setNotice({ tone: "error", text: error instanceof Error ? error.message : "The profile photo could not be removed." }); }
    finally { setBusy(""); }
  };

  if (sessionLoading || !session || !profile || !draft) return <main className={styles.loading} aria-busy="true">Preparing your profile…</main>;

  const admin = isWorkspaceAdmin(session.roles);
  const tabs: Array<[Tab, string]> = admin ? [["profile", "Profile"], ["settings", "Settings"]] : [["profile", "Profile"], ["settings", "Settings"], ["activity", "Activity"]];
  const saveText = saveState === "saving" ? "Saving…" : saveState === "error" ? "Not saved" : saveState === "saved" ? "All changes saved" : "Changes save automatically";
  const emailSet = (key: string, value: boolean) => {
    const next = emails.map((entry) => entry.key === key ? { ...entry, receiving: value } : entry);
    setEmails(next);
    // Per-email choices replace the two old blanket switches.
    change({ settings: { ...draft.settings, email_idea_updates: true, email_approval_updates: true, email_opt_outs: next.filter((entry) => entry.can_turn_off && !entry.receiving).map((entry) => entry.key) } });
  };

  return <AdminShell session={session} active="profile" title="Profile" actions={<div className={styles.titleTools}>
    <nav className={styles.tabs} aria-label="Profile sections">{tabs.map(([key, label]) => <button key={key} type="button" aria-current={tab === key ? "page" : undefined} onClick={() => openTab(key)}>{label}</button>)}</nav>
    {tab === "profile" ? <button type="button" className={styles.previewToggle} aria-pressed={previewing} onClick={() => setPreviewing(!previewing)}><Eye size={16} aria-hidden="true" />{previewing ? "Back to your view" : "Preview as colleague"}</button> : null}
    {tab === "settings" ? <span className={styles.saveState} data-state={saveState} aria-live="polite">{saveState === "saved" ? <Check size={15} aria-hidden="true" /> : null}{saveText}</span> : null}
  </div>}>
    {notice ? <DismissibleNotice tone={notice.tone} onDismiss={() => setNotice(null)}>{notice.text}</DismissibleNotice> : null}

    {tab === "profile" ? <div className={styles.tabBody}>
      {previewing ? <p className={styles.previewBanner} role="status"><Eye size={16} aria-hidden="true" />This is exactly what colleagues see when they open your profile.</p> : null}
      {publicView ? <>
        <ProfileHeader profile={publicView}
          photo={previewing ? undefined : <span className={styles.photoWrap}><ProfileAvatar name={profile.display_name} userId={session.user.id} size="large" hasPhoto={profile.has_photo} /><button type="button" className={styles.photoEdit} aria-label="Change photo" onClick={() => openTab("settings")}><Camera size={15} aria-hidden="true" /></button></span>}
          signedInText={previewing ? undefined : overview?.last_signed_in_at ? `Signed in ${signedInAt(overview.last_signed_in_at)}` : undefined}
          actions={previewing ? null : <button type="button" className={styles.secondary} onClick={() => openTab("settings")}><Pencil size={15} aria-hidden="true" />Edit details</button>} />
        <Contribution profile={publicView} privateSavings={!previewing && overview?.savings_lakhs != null ? { lakhs: overview.savings_lakhs, isPublic: overview.savings_public } : undefined} />
        <div className={styles.pair}>
          <Recognition profile={publicView} />
          {!previewing && overview ? <WaitingOnYou overview={overview} onDrafts={() => { setWorkFilter("drafts"); document.getElementById("your-work")?.scrollIntoView({ behavior: "smooth" }); }} /> : null}
        </div>
        {!previewing && overview ? <YourWork work={overview.work} filter={workFilter} onFilter={setWorkFilter} /> : null}
      </> : <div className={styles.skeleton} aria-label="Loading your profile"><span /><span /></div>}
    </div> : null}

    {tab === "settings" ? <form className={styles.settings} onSubmit={(event) => event.preventDefault()}>
      <SectionCard icon={<UserRound size={17} />} title="Details">
        <div className={styles.identity}>
          <div className={styles.profileHeader}><ProfileAvatar name={draft.name || profile.display_name} userId={session.user.id} size="large" hasPhoto={profile.has_photo} /><div><strong>{draft.name || profile.display_name}</strong><div className={styles.photoActions}><label><Camera size={16} />{profile.has_photo ? "Replace photo" : "Add photo"}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => { void uploadPhoto(event.target.files?.[0]); event.target.value = ""; }} /></label>{profile.has_photo ? <button type="button" onClick={() => void removePhoto()} disabled={Boolean(busy)}><Trash2 size={16} />Remove</button> : null}</div><small>JPEG, PNG or WebP, up to 2 MB.</small></div></div>
          <div className={styles.fields}>
            {profile.name_from_hr
              ? <div className={styles.readOnly}><span>Name</span><strong>{profile.display_name}</strong><small>From the HR directory</small></div>
              : <label className={styles.field}><span>Display name</span><input value={draft.name} minLength={2} maxLength={200} required onChange={(event) => change({ name: event.target.value })} />{draft.name.trim().length < 2 ? <small className={styles.fieldError}>Enter at least 2 characters.</small> : null}</label>}
            <div className={styles.readOnly}><span>Email</span><strong>{profile.email}</strong><small>Your sign-in account</small></div>
          </div>
          <WorkLocation profile={profile} draft={draft} onChange={change} />
          <dl className={styles.facts}><div><dt>Organisation</dt><dd>{profile.tenant_name}</dd></div><div><dt>Access</dt><dd>{roleNames(profile.roles)}</dd></div></dl>
        </div>
      </SectionCard>
      <SectionCard id="privacy" icon={<Lock size={17} />} title="Privacy" description="What colleagues see on your profile.">
        <div className={styles.privacy}>
          <Preference label="Show my savings on my profile" description={draft.settings.show_savings_on_profile ? "Colleagues see this year's savings from your ideas." : "Hidden. Only you see your savings here."} value={Boolean(draft.settings.show_savings_on_profile)} onChange={(value) => change({ settings: { ...draft.settings, show_savings_on_profile: value } })} />
          <button type="button" className={styles.linkButton} onClick={() => { openTab("profile"); setPreviewing(true); }}><Eye size={15} aria-hidden="true" />Preview as colleague</button>
        </div>
      </SectionCard>
      {emails.length ? <SectionCard icon={<Mail size={17} />} title="Emails" description="Turn off what you don't need. Locked ones are required by your workspace.">
        <div className={styles.emailFolds}>{Object.entries(emailGroups).map(([group, title]) => {
          const items = emails.filter((item) => item.group === group);
          if (!items.length) return null;
          const optional = items.filter((item) => item.can_turn_off);
          const open = openEmails === group;
          return <div key={group} className={styles.emailFold}>
            <button type="button" aria-expanded={open} onClick={() => setOpenEmails(open ? "" : group)}><strong>{title}</strong><span>{optional.length ? `${optional.filter((item) => item.receiving).length} of ${optional.length} on` : "All required"}</span><ChevronDown size={16} aria-hidden="true" /></button>
            {open ? <div className={styles.emailGroup}>{items.map((item) => item.can_turn_off
              ? <Preference key={item.key} label={item.label} description={item.description} value={item.receiving} onChange={(value) => emailSet(item.key, value)} />
              : <div key={item.key} className={styles.requiredEmail}><span><strong>{item.label}</strong><small>{item.description}</small></span><em><Lock size={13} aria-hidden="true" />Required</em></div>)}</div> : null}
          </div>;
        })}</div>
      </SectionCard> : null}
      <SectionCard icon={<BellRing size={17} />} title="Preferences">
        <div className={styles.preferences}>
          <Preference label="Compact lists" description="More rows on screen where lists support it." value={draft.settings.compact_lists} onChange={(value) => change({ settings: { ...draft.settings, compact_lists: value } })} />
          <div className={styles.timezone}><SelectField id="profile-timezone" name="timezone" label="Timezone" value={draft.settings.timezone} options={timezones} onChange={(value) => change({ settings: { ...draft.settings, timezone: value } })} /></div>
        </div>
      </SectionCard>
      <section className={styles.account} aria-labelledby="profile-account">
        <div><h2 id="profile-account">Account</h2><p>{overview?.last_signed_in_at ? `Signed in ${signedInAt(overview.last_signed_in_at)}` : "Signed in"} · {roleNames(profile.roles)} in {profile.tenant_name}</p></div>
        <button className={styles.signOut} type="button" onClick={() => void signOut()} disabled={Boolean(busy)}><LogOut size={16} aria-hidden="true" />{busy === "signout" ? "Signing out" : "Sign out"}</button>
      </section>
    </form> : null}

    {tab === "activity" && !admin ? <section className={styles.activity} aria-label="Your activity"><AuditLog session={session} embedded /></section> : null}
  </AdminShell>;
}

function Preference({ label, description, value, onChange }: { label: string; description: string; value: boolean; onChange: (value: boolean) => void }) {
  return <button className={styles.preference} type="button" aria-pressed={value} onClick={() => onChange(!value)}><span><strong>{label}</strong><small>{description}</small></span><i data-on={value}><b /></i></button>;
}


/** Site and department: from the HR directory (read-only) when linked, otherwise chosen here. */
function WorkLocation({ profile, draft, onChange }: { profile: Profile; draft: Draft; onChange: (patch: Partial<Draft>) => void }) {
  if (profile.hr_managed) {
    const name = (items: OrgOption[], id: string | null) => items.find((item) => item.id === id)?.name ?? "Not set";
    return <div className={styles.fields}>
      <div className={styles.readOnly}><span>Site</span><strong>{name(profile.sites, profile.site_id)}</strong><small>From the HR directory.</small></div>
      <div className={styles.readOnly}><span>Department</span><strong>{name(profile.departments, profile.department_id)}</strong><small>From the HR directory.</small></div>
    </div>;
  }
  if (!profile.sites.length && !profile.departments.length) return null;
  const departments = profile.departments.filter((item) => !draft.site_id || item.applies_to_all_sites || !item.site_ids.length || item.site_ids.includes(draft.site_id));
  return <div className={styles.fields}>
    {profile.sites.length ? <SelectField id="profile-site" name="site_id" label="Site" value={draft.site_id ?? ""} options={[{ value: "", label: "Not set" }, ...profile.sites.map((item) => ({ value: item.id, label: item.name }))]} onChange={(value) => onChange({ site_id: value || null, department_id: departments.some((item) => item.id === draft.department_id && (!value || item.applies_to_all_sites || !item.site_ids.length || item.site_ids.includes(value))) ? draft.department_id : null })} /> : null}
    {profile.departments.length ? <SelectField id="profile-department" name="department_id" label="Department" value={draft.department_id ?? ""} options={[{ value: "", label: "Not set" }, ...departments.map((item) => ({ value: item.id, label: item.name }))]} onChange={(value) => onChange({ department_id: value || null })} /> : null}
    <small className={styles.orgNote}>New ideas start with these.</small>
  </div>;
}


function WaitingOnYou({ overview, onDrafts }: { overview: Overview; onDrafts: () => void }) {
  const rows: Array<{ count: number; label: string; detail: string; href?: string; onClick?: () => void }> = [
    { count: overview.drafts, label: overview.drafts === 1 ? "Draft to finish" : "Drafts to finish", detail: "Ideas you haven't submitted yet", onClick: onDrafts },
    { count: overview.endorsement_requests, label: overview.endorsement_requests === 1 ? "Endorsement request" : "Endorsement requests", detail: "Colleagues asked you to back their idea", href: "/notifications" },
    { count: overview.join_requests, label: "Asking to join your team", detail: "Accept or decline in your Inbox", href: "/notifications" },
    { count: overview.endorsements_given, label: "Endorsements you gave", detail: "This financial year" },
  ];
  return <section className={styles.waiting} aria-labelledby="waiting-title">
    <header><h2 id="waiting-title">Waiting on you</h2><small><Lock size={12} aria-hidden="true" />Only you see this</small></header>
    <ul>{rows.map((row) => {
      const body = <><strong>{row.count}</strong><span><b>{row.label}</b><small>{row.detail}</small></span>{row.href || row.onClick ? <ArrowRight size={16} aria-hidden="true" /> : null}</>;
      return <li key={row.label}>{row.href ? <Link href={row.href}>{body}</Link> : row.onClick ? <button type="button" onClick={row.onClick} disabled={!row.count}>{body}</button> : <div>{body}</div>}</li>;
    })}</ul>
  </section>;
}

const roleLabels: Record<Work["role"], string> = { owner: "Owner", team: "Team", endorser: "Endorsed" };
const projectLabels: Record<string, string> = { charter_in_progress: "Charter in progress", ready_to_start: "Ready to start", in_progress: "In progress", on_hold: "On hold", completion_review: "Completion review", oe_verified: "OE verified", finance_validation: "Finance validation", success: "Completed", cancelled: "Cancelled" };

function YourWork({ work, filter, onFilter }: { work: Work[]; filter: WorkFilter; onFilter: (value: WorkFilter) => void }) {
  const count = (key: WorkFilter) => key === "all" ? work.length : key === "drafts" ? work.filter((item) => item.status === "draft").length : work.filter((item) => item.role === key).length;
  const filters: Array<[WorkFilter, string]> = [["all", "All"], ["owner", "Owner"], ["team", "Team"], ["endorser", "Endorsed"], ["drafts", "Drafts"]];
  const shown = work.filter((item) => filter === "all" || (filter === "drafts" ? item.status === "draft" : item.role === filter));
  return <section className={styles.work} id="your-work" aria-labelledby="work-title">
    <header><h2 id="work-title">Your ideas and projects</h2><small><Lock size={12} aria-hidden="true" />Only you see this</small></header>
    <div className={styles.chips} role="group" aria-label="Filter by your part">{filters.map(([key, label]) => <button key={key} type="button" aria-pressed={filter === key} onClick={() => onFilter(key)}>{label} {count(key)}</button>)}</div>
    {shown.length ? <ul>{shown.map((item) => <li key={item.idea_id}>
      <span className={styles.workTitle}><Link href={`/ideas/${item.idea_id}`}>{item.title}</Link><small>{item.reference}{item.project_reference ? <> · <Link href={`/projects/${item.project_id}`}>{item.project_reference}</Link> {projectLabels[item.project_status ?? ""] ?? ""}</> : null}</small></span>
      <span className={styles.role}>{roleLabels[item.role]}</span>
      <IdeaStatusPill status={item.status} />
    </li>)}</ul> : <p className={styles.emptyWork}>{work.length ? "Nothing here for this filter." : "Ideas you submit, join or endorse show here."}</p>}
  </section>;
}

function signedInAt(value: string) {
  const when = new Date(value);
  const time = when.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
  const today = new Date().toDateString() === when.toDateString();
  return today ? `today at ${time}` : `${when.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })} at ${time}`;
}
