"use client";

import { ArrowLeft, Check, EyeOff, Hand, Banknote, LockKeyhole, Shield, Timer, Users, X } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { IdeaEndorsements } from "@/components/ideas/idea-endorsements";
import { IdeaStatusPill } from "@/components/ui/idea-status";
import { initials } from "@/components/ui/people";
import { PersonAvatar } from "@/components/ui/person-avatar";
import { PersonLink } from "@/components/ui/person-link";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { LifecycleNav, lifecycleStage } from "@/components/ui/lifecycle-nav";
import { IdeaAttachments } from "@/components/ideas/idea-attachments";
import { IdeaCase } from "@/components/ideas/idea-case";
import { DecisionStamp, type Decision } from "@/components/ui/decision-stamp";
import { CompletionRibbon } from "@/components/ui/completion-ribbon";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { ReclassifyButton, type ReclassifyState } from "@/components/ideas/reclassify-idea";
import { ApprovalSection, NextStepBanner, useIdeaManagement } from "../idea-management";
import styles from "./summary.module.css";

type JoinState = "owner" | "member" | "pending" | "available" | "closed" | "not_allowed";
type JoinRequest = { id: string; requester_name: string; requester_email: string; requester_user_id?: string | null; message: string; created_at: string };
type JourneyStage = { stage_name: string; status: string; round_number: number; stage_order: number };
export type IdeaSummaryRecord = {
  id: string; reference: string; title: string; status: string | null; idea_type: string; category: string | null; submitted_at: string | null;
  contributor: string | null; submitter_user_id?: string | null; subcategory: string | null; process_area: string | null; impacts: string[] | null;
  measure_name?: string | null; current_state: string | null; baseline_uom: string | null; target_state: string | null; target_uom: string | null;
  problem_statement: string | null; business_case: string | null;
  estimated_annual_saving: string | null; cost_avoidance: string | null; investment_required: string | null; financial_currency?: string; impact_comment?: string | null; financial_comment?: string | null;
  site: string | null; department: string | null; approval_journey: JourneyStage[];
  charter_available: boolean; charter_submitted: boolean; can_manage: boolean; can_view_documents?: boolean; project_id?: string | null;
  team: string[]; people?: Array<{ user_id: string | null; name: string; role: "owner" | "member"; photo_version: number | null }>; join_state: JoinState; join_requests: JoinRequest[];
  shows_operational: boolean; shows_narrative: boolean; shows_contributor: boolean; shows_financials: boolean;
  /** Review outcome; only sent to the idea's owner, approvers and Workspace Admins. */
  decision?: Decision | null; decided_at?: string | null; decided_by?: string | null; decided_stage?: string | null; project_status?: string | null;
  /** Workspace Admins only, on a submitted idea: its current classification for "Reclassify". */
  reclassify?: ReclassifyState | null;
};

export const impactLabels: Record<string, string> = { safety: "Safety", quality: "Quality", delivery: "Delivery / OTIF", cost: "Cost", productivity: "People Productivity" };
const hiddenCopy = "Hidden by your workspace's sharing policy";

/**
 * The one page for an idea. Everyone reads it (fields the sharing policy hides never reach the browser);
 * the owner, its approvers and Workspace Admins also get what to do next and the approval section here.
 */
export function IdeaSummary({ ideaId }: { ideaId: string }) {
  const router = useRouter();
  const { session, loading } = useSession();
  const [idea, setIdea] = useState<IdeaSummaryRecord | null>(null);
  const [failure, setFailure] = useState<"" | "private" | "missing" | "error">("");
  const [notice, setNotice] = useState("");

  const load = useCallback(async () => {
    setFailure("");
    try {
      const response = await apiRequest(`/ideas/${ideaId}/summary`);
      if (response.status === 401) { router.replace("/sign-in"); return; }
      if (response.status === 403) { setFailure("private"); return; }
      if (response.status === 404) { setFailure("missing"); return; }
      if (!response.ok) throw new Error();
      setIdea(await response.json() as IdeaSummaryRecord);
    } catch { setFailure("error"); }
  }, [ideaId, router]);

  useEffect(() => { if (!session) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load, session]);

  const management = useIdeaManagement(ideaId, Boolean(idea?.can_manage), () => void load());
  // Links from Home and the Inbox jump to the approval section, which appears once its data loads.
  useEffect(() => {
    if (!management.idea || typeof window === "undefined") return;
    const wantsApproval = window.location.hash === "#approval" || new URLSearchParams(window.location.search).get("section") === "approval";
    if (wantsApproval) document.getElementById("approval")?.scrollIntoView({ block: "start" });
  }, [management.idea]);

  if (loading || !session) return <main className={styles.loading}>Opening idea</main>;

  if (failure || !idea) {
    const copy = {
      private: { title: "This idea isn't shared in the Idea Bank", body: "Drafts and ideas being corrected stay with their owner and approvers until they're submitted." },
      missing: { title: "We couldn't find this idea", body: "It may have been withdrawn, or the link may be incomplete." },
      error: { title: "This idea couldn't be loaded", body: "Check your connection and try again." },
      "": null,
    }[failure];
    return <AdminShell session={session} active="ideas" title={copy?.title ?? "Loading idea"}>
      {copy ? <div className={styles.unavailable}><LockKeyhole size={22} aria-hidden="true" /><p>{copy.body}</p><div>{failure === "error" ? <button type="button" onClick={() => void load()}>Try again</button> : null}<Link href="/ideas"><ArrowLeft size={16} aria-hidden="true" />Back to Idea Bank</Link></div></div> : <div className={styles.skeleton} aria-label="Loading idea"><span /><span /><span /></div>}
    </AdminShell>;
  }

  const anyHidden = !idea.shows_operational || !idea.shows_narrative || !idea.shows_contributor || !idea.shows_financials;
  const saving = Number(idea.estimated_annual_saving || 0);
  const investment = Number(idea.investment_required || 0);
  // Same yearly benefit the submission form uses for payback: saving plus cost avoidance.
  const benefit = saving + Number(idea.cost_avoidance || 0);

  return <AdminShell
    session={session}
    active="ideas"
    eyebrow={`${idea.reference} · ${idea.idea_type === "project" ? "Project" : "Kaizen"}`}
    title={idea.title}
    // The Idea Bank is open to everyone: they see the idea, not where it is in review.
    actions={(idea.can_manage && idea.status) || idea.reclassify ? <div className={styles.headerActions}>
      {idea.reclassify ? <ReclassifyButton ideaId={idea.id} current={idea.reclassify} onDone={(message) => { setNotice(message); void load(); }} /> : null}
      {idea.can_manage && idea.status ? <IdeaStatusPill status={idea.status} /> : null}
    </div> : undefined}
  >
    {notice ? <DismissibleNotice onDismiss={() => setNotice("")}>{notice}</DismissibleNotice> : null}
    <div className={styles.sections}>
    {idea.can_manage ? <LifecycleNav ideaId={idea.id} reference={idea.reference} projectId={idea.project_id ?? null} stage={lifecycleStage(idea.status ?? "")} current="idea" rejected={idea.status === "rejected"} /> : null}
    {idea.can_manage ? <NextStepBanner management={management} /> : null}

    {idea.project_status === "success" ? <CompletionRibbon /> : null}
    {idea.decision ? <div className={styles.stampSlot} data-below-ribbon={idea.project_status === "success" || undefined}><DecisionStamp decision={idea.decision} decidedAt={idea.decided_at} decidedBy={idea.decided_by} stage={idea.decided_stage} organisation={session.tenant.name} /></div> : null}
    <p className={styles.byline}>
      {idea.shows_contributor ? <span className={styles.person}><span aria-hidden="true">{initials(idea.contributor)}</span><PersonLink userId={idea.submitter_user_id}>{idea.contributor ?? "Unknown contributor"}</PersonLink></span> : <span className={styles.person}><span aria-hidden="true"><EyeOff size={13} /></span>Contributor hidden</span>}
      {idea.submitted_at ? <span>Submitted {formatDate(idea.submitted_at)}</span> : null}
      {idea.category ? <span>{idea.category}{idea.subcategory ? ` · ${idea.subcategory}` : ""}</span> : null}
    </p>


    {idea.shows_financials ? (saving || investment || idea.cost_avoidance ? <section className={styles.values} aria-label="Value case">
      {saving ? <Value icon={<Banknote size={16} />} label="Annual saving" value={compactCurrency(saving, idea.financial_currency)} note={idea.cost_avoidance ? `Plus ${compactCurrency(Number(idea.cost_avoidance), idea.financial_currency)} cost avoidance` : "Estimated at submission"} /> : null}
      {investment ? <Value icon={<Banknote size={16} />} label="Investment" value={compactCurrency(investment, idea.financial_currency)} /> : null}
      {benefit && investment ? <Value icon={<Timer size={16} />} label="Payback" value={`${(investment / (benefit / 12)).toFixed(1)} months`} /> : null}
    </section> : null) : <Hidden what="Financial estimates" />}

    <section className={styles.caseSection} aria-label="The case">
      <IdeaCase rows={caseRows(idea)} />
    </section>

    <section className={styles.team} aria-labelledby="summary-team">
      <h2 id="summary-team">Team</h2>
      <ul>
        {teamPeople(idea).map((person) => <li key={person.user_id ?? person.name}><PersonAvatar name={person.name} userId={person.user_id} photoVersion={person.photo_version} /><div><strong><PersonLink userId={person.user_id}>{person.name}</PersonLink></strong><small>{person.role === "owner" ? "Owner" : "Team member"}</small></div></li>)}
      </ul>
      <JoinPanel idea={idea} onChanged={load} />
      {idea.join_requests.length ? <JoinRequests ideaId={idea.id} requests={idea.join_requests} onChanged={load} /> : null}
    </section>

    <section className={styles.facts} aria-labelledby="summary-endorsements"><h2 id="summary-endorsements">Endorsements</h2><IdeaEndorsements ideaId={idea.id} viewerId={session.user.id} bare /></section>

    <section className={styles.facts} aria-labelledby="summary-details">
      <h2 id="summary-details">Details</h2>
      <dl>
        <Fact label="Impact">{idea.shows_operational ? (idea.impacts?.length ? idea.impacts.map((impact) => impactLabels[impact] ?? impact).join(", ") : "Not provided") : null}</Fact>
        {idea.impact_comment ? <Fact label="Impact comments">{idea.impact_comment}</Fact> : null}
        {idea.financial_comment ? <Fact label="Financial comments">{idea.financial_comment}</Fact> : null}
        <Fact label="Category">{idea.category ?? "Unclassified"}</Fact>
        <Fact label="Subcategory">{idea.shows_operational ? idea.subcategory ?? "Not provided" : null}</Fact>
        <Fact label="Site">{idea.shows_operational ? idea.site ?? "Not provided" : null}</Fact>
        <Fact label="Department">{idea.shows_operational ? idea.department ?? "Not provided" : null}</Fact>
      </dl>
    </section>

    {idea.can_view_documents ? <section className={styles.facts} aria-labelledby="summary-documents"><h2 id="summary-documents">Supporting documents</h2><IdeaAttachments ideaId={idea.id} editable={false} /></section> : null}

    {idea.can_manage ? <ApprovalSection management={management} /> : null}

    {anyHidden ? <p className={styles.policyNote}><Shield size={16} aria-hidden="true" />Your workspace shares a limited view of ideas in the Idea Bank. The idea&apos;s owner, its approvers, and Workspace Admins can see everything.</p> : null}
    </div>
  </AdminShell>;
}

/** Problem, proposed improvement actions and expected result, as rows an approver can tell apart at a glance. */
export function caseRows(idea: IdeaSummaryRecord) {
  const change = idea.current_state || idea.target_state ? `${measure(idea.current_state, idea.baseline_uom) || "Not set"} → ${measure(idea.target_state, idea.target_uom) || "Not set"}` : "Not provided.";
  const result = idea.measure_name ? <><strong>{idea.measure_name}</strong>{": "}{change}</> : change;
  return [
    { label: "Problem", question: "What happens today", content: idea.shows_narrative ? idea.problem_statement || "Not provided." : <Hidden what="The problem statement" inline /> },
    { label: "Proposed improvement actions", question: "What will change", content: idea.shows_narrative ? idea.business_case || "Not provided." : <Hidden what="The proposed improvement actions" inline /> },
    { label: "Expected result", question: "Measure before → after", content: idea.shows_operational ? result : <Hidden what="The measure" inline /> },
  ];
}

/** Team with photos when the API sends people; falls back to names for older responses. */
export function teamPeople(idea: IdeaSummaryRecord) {
  if (idea.people?.length) return idea.people;
  return [
    { user_id: idea.submitter_user_id ?? null, name: idea.contributor ?? "Unknown", role: "owner" as const, photo_version: null },
    ...idea.team.filter((name) => name !== idea.contributor).map((name) => ({ user_id: null, name, role: "member" as const, photo_version: null })),
  ];
}

/** What this viewer can do about joining the team. Owners see requests instead. */
export function JoinPanel({ idea, onChanged }: { idea: IdeaSummaryRecord; onChanged: () => Promise<void> }) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const send = async (method: "POST" | "DELETE") => {
    setBusy(true); setError("");
    try {
      const response = await apiRequest(method === "POST" ? `/ideas/${idea.id}/join-requests` : `/ideas/${idea.id}/join-requests/mine`, method === "POST" ? { method, body: JSON.stringify({ message }) } : { method });
      if (!response.ok) { const body = await response.json().catch(() => null) as { detail?: string } | null; throw new Error(body?.detail ?? "That didn't go through. Try again."); }
      setMessage(""); await onChanged();
    } catch (caught) { setError(caught instanceof Error ? caught.message : "That didn't go through. Try again."); }
    finally { setBusy(false); }
  };
  const owner = idea.contributor ?? "The owner";
  if (idea.join_state === "member") return <p className={styles.joinNote} data-tone="success"><Check size={16} aria-hidden="true" />You&apos;re on this team.</p>;
  if (idea.join_state === "closed") return <p className={styles.joinNote}><Hand size={16} aria-hidden="true" />You can ask to join once this idea is approved.</p>;
  if (idea.join_state === "pending") return <div className={styles.join}><p><strong>You&apos;ve asked to join.</strong> {owner} will accept or decline your request.</p><button type="button" className={styles.secondary} disabled={busy} onClick={() => void send("DELETE")}>{busy ? "Withdrawing" : "Withdraw request"}</button>{error ? <p role="alert" className={styles.joinError}>{error}</p> : null}</div>;
  if (idea.join_state !== "available") return null;
  return <form className={styles.join} onSubmit={(event) => { event.preventDefault(); void send("POST"); }}>
    <p><strong>Want to help deliver this?</strong> Ask {owner} to add you to the team.</p>
    <label>Why you&apos;d like to join <span>Optional</span><textarea value={message} maxLength={500} rows={2} onChange={(event) => setMessage(event.target.value)} placeholder="I run Line 3 and can help with trials." /></label>
    <button type="submit" disabled={busy}><Users size={16} aria-hidden="true" />{busy ? "Sending request" : "Ask to join"}</button>
    {error ? <p role="alert" className={styles.joinError}>{error}</p> : null}
  </form>;
}

/** Pending requests, shown to the idea's owner and Workspace Admins. */
export function JoinRequests({ ideaId, requests, onChanged }: { ideaId: string; requests: JoinRequest[]; onChanged: () => Promise<void> | void }) {
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const answer = async (requestId: string, decision: "accept" | "decline") => {
    setBusy(requestId); setError("");
    try {
      const response = await apiRequest(`/ideas/${ideaId}/join-requests/${requestId}/${decision}`, { method: "POST" });
      if (!response.ok) { const body = await response.json().catch(() => null) as { detail?: string } | null; throw new Error(body?.detail ?? "That didn't go through. Try again."); }
      window.dispatchEvent(new Event("transpire:inbox-changed"));
      await onChanged();
    } catch (caught) { setError(caught instanceof Error ? caught.message : "That didn't go through. Try again."); }
    finally { setBusy(""); }
  };
  return <div className={styles.requests}>
    <h3>{requests.length === 1 ? "1 person wants to join" : `${requests.length} people want to join`}</h3>
    {requests.map((request) => <article key={request.id}>
      <span aria-hidden="true">{initials(request.requester_name)}</span>
      <div><strong><PersonLink userId={request.requester_user_id}>{request.requester_name}</PersonLink></strong><small>{request.requester_email}</small>{request.message ? <p>&ldquo;{request.message}&rdquo;</p> : null}</div>
      <div className={styles.requestActions}>
        <button type="button" disabled={Boolean(busy)} onClick={() => void answer(request.id, "accept")}><Check size={16} aria-hidden="true" />Add to team</button>
        <button type="button" className={styles.secondary} disabled={Boolean(busy)} onClick={() => void answer(request.id, "decline")}><X size={16} aria-hidden="true" />Decline</button>
      </div>
    </article>)}
    {error ? <p role="alert" className={styles.joinError}>{error}</p> : null}
  </div>;
}

function Value({ icon, label, value, note }: { icon: ReactNode; label: string; value: string; note?: string }) {
  return <div className={styles.value}><span aria-hidden="true">{icon}</span><strong>{value}</strong><small>{label}</small>{note ? <em>{note}</em> : null}</div>;
}

export function Hidden({ what, inline = false }: { what: string; inline?: boolean }) {
  return <p className={styles.hidden} data-inline={inline}><EyeOff size={15} aria-hidden="true" />{what}: {hiddenCopy.toLowerCase()}.</p>;
}

/** A row whose null child means the policy hid it. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return <div><dt>{label}</dt><dd data-hidden={children === null}>{children ?? <><EyeOff size={14} aria-hidden="true" />Hidden</>}</dd></div>;
}

export function measure(value: string | null, uom: string | null) { return [value, uom].filter(Boolean).join(" "); }
export function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(value)); }
export function compactCurrency(value: number, currency = "INR") { return new Intl.NumberFormat(currency === "INR" ? "en-IN" : "en-US", { style: "currency", currency, notation: "compact", maximumFractionDigits: 1 }).format(value); }
