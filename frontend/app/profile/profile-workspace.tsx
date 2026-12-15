"use client";

import { isWorkspaceAdmin, roleNames } from "@/lib/roles";
import { BellRing, Camera, Check, FileClock, Lock, LogOut, Mail, Trash2, TrendingUp, UserRound } from "lucide-react";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { useEffect, useMemo, useRef, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { AuditLog } from "@/app/audit/audit-workspace";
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

  const weeks = useMemo(() => {
    if (!profile) return [];
    const cells = [...profile.contributions];
    const leading = new Date(`${cells[0]?.date}T00:00:00`).getDay();
    return [...Array.from({ length: leading }, () => null), ...cells];
  }, [profile]);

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

  return <AdminShell session={session} active="profile" title="Profile">
    {notice ? <DismissibleNotice tone={notice.tone} onDismiss={() => setNotice(null)}>{notice.text}</DismissibleNotice> : null}
    <form className={styles.layout} onSubmit={(event) => event.preventDefault()}>
      <div className={styles.stack}>
        <SectionCard icon={<UserRound size={17} />} title="Your details">
          <div className={styles.identity}>
            <div className={styles.profileHeader}><ProfileAvatar name={draft.name || profile.display_name} size="large" hasPhoto={profile.has_photo} /><div><strong>{draft.name || profile.display_name}</strong><div className={styles.photoActions}><label><Camera size={16} />{profile.has_photo ? "Replace photo" : "Add photo"}<input type="file" accept="image/jpeg,image/png,image/webp" onChange={(event) => { void uploadPhoto(event.target.files?.[0]); event.target.value = ""; }} /></label>{profile.has_photo ? <button type="button" onClick={() => void removePhoto()} disabled={Boolean(busy)}><Trash2 size={16} />Remove</button> : null}</div><small>JPEG, PNG, or WebP. Maximum 2 MB.</small></div></div>
            <div className={styles.fields}>
              {profile.name_from_hr
                ? <div className={styles.readOnly}><span>Name</span><strong>{profile.display_name}</strong><small>From the HR directory.</small></div>
                : <label className={styles.field}><span>Display name</span><input value={draft.name} minLength={2} maxLength={200} required onChange={(event) => change({ name: event.target.value })} />{draft.name.trim().length < 2 ? <small className={styles.fieldError}>Enter at least 2 characters.</small> : null}</label>}
              <div className={styles.readOnly}><span>Email address</span><strong>{profile.email}</strong><small>Managed by your authenticated account.</small></div>
            </div>
            <WorkLocation profile={profile} draft={draft} onChange={change} />
            <dl className={styles.facts}><div><dt>Organisation</dt><dd>{profile.tenant_name}</dd></div><div><dt>Access</dt><dd>{roleNames(profile.roles)}</dd></div></dl>
          </div>
        </SectionCard>
        {emails.length ? <SectionCard icon={<Mail size={17} />} title="Emails" description="Turn off the emails you don't need. Some are required by your workspace.">
          <div className={styles.emailGroups}>{Object.entries(emailGroups).map(([group, title]) => {
            const items = emails.filter((item) => item.group === group);
            if (!items.length) return null;
            return <div key={group} className={styles.emailGroup}><h3>{title}</h3>{items.map((item) => item.can_turn_off
              ? <Preference key={item.key} label={item.label} description={item.description} value={item.receiving} onChange={(value) => {
                const next = emails.map((entry) => entry.key === item.key ? { ...entry, receiving: value } : entry);
                setEmails(next);
                // Per-email choices replace the two old blanket switches.
                change({ settings: { ...draft.settings, email_idea_updates: true, email_approval_updates: true, email_opt_outs: next.filter((entry) => entry.can_turn_off && !entry.receiving).map((entry) => entry.key) } });
              }} />
              : <div key={item.key} className={styles.requiredEmail}><span><strong>{item.label}</strong><small>{item.description}</small></span><em><Lock size={13} aria-hidden="true" />Required</em></div>)}</div>;
          })}</div>
        </SectionCard> : null}
        <SectionCard icon={<BellRing size={17} />} title="Preferences">
          <div className={styles.preferences}>
            <Preference label="Compact list density" description="Show more list rows when this preference is supported." value={draft.settings.compact_lists} onChange={(value) => change({ settings: { ...draft.settings, compact_lists: value } })} />
            <Preference label="Show my savings on my profile" description="Colleagues who open your profile see this year's savings from your ideas." value={Boolean(draft.settings.show_savings_on_profile)} onChange={(value) => change({ settings: { ...draft.settings, show_savings_on_profile: value } })} />
            <div className={styles.timezone}><SelectField id="profile-timezone" name="timezone" label="Timezone" value={draft.settings.timezone} options={timezones} onChange={(value) => change({ settings: { ...draft.settings, timezone: value } })} /></div>
          </div>
          <div className={styles.actions}><span className={styles.saveState} data-state={saveState} aria-live="polite">{saveState === "saving" ? "Saving…" : saveState === "error" ? "Not saved" : saveState === "saved" ? <><Check size={15} aria-hidden="true" />All changes saved</> : "Changes save automatically"}</span><button className={styles.secondary} type="button" onClick={() => void signOut()} disabled={Boolean(busy)}><LogOut size={16} />{busy === "signout" ? "Signing out" : "Sign out"}</button></div>
        </SectionCard>
      </div>
      <SectionCard className={styles.rhythm} icon={<TrendingUp size={17} />} title="Your activity" description="Ideas submitted in the last 12 months" tinted>
        <dl className={styles.totals}><div><dt>Submitted</dt><dd>{profile.submitted_ideas}</dd></div>{profile.total_ideas > profile.submitted_ideas ? <div><dt>Drafts</dt><dd>{profile.total_ideas - profile.submitted_ideas}</dd></div> : null}</dl>
        <div className={styles.graphFrame}><div className={styles.graph} aria-label="Idea contributions over the last year">{weeks.map((day, index) => day ? <span key={day.date} data-level={Math.min(day.count, 4)} title={`${day.date}: ${day.count} ${day.count === 1 ? "idea" : "ideas"}`} aria-label={`${day.date}: ${day.count} ${day.count === 1 ? "idea" : "ideas"}`} /> : <i key={`blank-${index}`} />)}</div></div>
        <div className={styles.legend}><span>Less</span>{[0, 1, 2, 3, 4].map((level) => <i key={level} data-level={level} />)}<span>More</span></div>
        
      </SectionCard>
    </form>
    {isWorkspaceAdmin(session.roles) ? null : <section className={styles.auditSection} id="audit-log" aria-labelledby="profile-audit-title">
      <header><span aria-hidden="true"><FileClock size={18} /></span><div><p>Accountability</p><h2 id="profile-audit-title">Audit log</h2><span>{isWorkspaceAdmin(session.roles) ? "Review governed activity across this organisation." : "Review events you performed or that affected your submissions."}</span></div></header>
      <AuditLog session={session} embedded />
    </section>}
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
