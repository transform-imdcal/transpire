"use client";

import { ArrowLeft, ArrowRight, Check, LockKeyhole, Shield } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { IdeaEndorsements } from "@/components/ideas/idea-endorsements";
import { IdeaAttachments } from "@/components/ideas/idea-attachments";
import { IdeaCase } from "@/components/ideas/idea-case";
import { IdeaJourney } from "@/components/ui/idea-journey";
import { IdeaStatusPill } from "@/components/ui/idea-status";
import { DecisionStamp } from "@/components/ui/decision-stamp";
import { CompletionRibbon } from "@/components/ui/completion-ribbon";
import { PersonAvatar } from "@/components/ui/person-avatar";
import { PersonLink } from "@/components/ui/person-link";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { CharterEditor } from "@/app/projects/[projectId]/charter/charter-editor";
import { ProjectWorkspace } from "@/app/projects/[projectId]/project-workspace";
import { ApprovalSection, useIdeaManagement } from "../idea-management";
import { Fact, Hidden, JoinPanel, JoinRequests, caseRows, teamPeople, compactCurrency, formatDate, impactLabels, type IdeaSummaryRecord } from "../summary/idea-summary";
import styles from "./idea-tabs.module.css";

type Tab = "overview" | "approval" | "charter" | "delivery";
type TabState = "done" | "current" | "locked" | "stopped" | "open";

/**
 * Sample: one place for an idea's whole life. The tabs follow the journey (idea, approval, charter,
 * delivery) and unlock as it moves on, so people never have to know that a charter or project is a
 * separate record. The charter and delivery tabs reuse the existing screens.
 */
export function IdeaTabs({ ideaId }: { ideaId: string }) {
  const router = useRouter();
  const { session, loading } = useSession();
  const [idea, setIdea] = useState<IdeaSummaryRecord | null>(null);
  const [failure, setFailure] = useState("");
  const [tab, setTab] = useState<Tab>(() => {
    if (typeof window === "undefined") return "overview";
    const requested = new URLSearchParams(window.location.search).get("tab");
    if (requested === "approval" || requested === "charter" || requested === "delivery") return requested;
    return window.location.hash === "#approval" ? "approval" : "overview";
  });

  const load = useCallback(async () => {
    setFailure("");
    try {
      const response = await apiRequest(`/ideas/${ideaId}/summary`);
      if (response.status === 401) { router.replace("/sign-in"); return; }
      if (response.status === 403) { setFailure("This idea isn't shared in the Idea Bank yet."); return; }
      if (response.status === 404) { setFailure("We couldn't find this idea."); return; }
      if (!response.ok) throw new Error();
      setIdea(await response.json() as IdeaSummaryRecord);
    } catch { setFailure("This idea couldn't be loaded. Check your connection and try again."); }
  }, [ideaId, router]);

  useEffect(() => { if (!session) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load, session]);
  const management = useIdeaManagement(ideaId, Boolean(idea?.can_manage), () => void load());

  const open = (next: Tab) => {
    setTab(next);
    const params = new URLSearchParams(window.location.search);
    params.set("tab", next);
    params.delete("section");
    window.history.replaceState(null, "", `?${params}`);
    window.scrollTo({ top: 0 });
  };

  if (loading || !session) return <main className={styles.loading}>Opening idea</main>;
  if (failure || !idea) return <AdminShell session={session} active="ideas" title={failure ? "Idea unavailable" : "Loading idea"}>
    {failure ? <div className={styles.locked}><LockKeyhole size={22} aria-hidden="true" /><p>{failure}</p><Link href="/ideas"><ArrowLeft size={16} aria-hidden="true" />Back to Idea Bank</Link></div> : <div className={styles.skeleton} aria-label="Loading idea"><span /><span /></div>}
  </AdminShell>;

  const states = tabStates(idea);
  const tabs: Array<{ id: Tab; label: string; note: string }> = [
    { id: "overview", label: "Idea", note: "What and why" },
    { id: "approval", label: "Approval", note: approvalNote(idea, management.actionable ? "Your decision" : null) },
    { id: "charter", label: "Charter", note: states.charter === "locked" ? "Opens once approved" : states.charter === "done" ? "Submitted" : "In progress" },
    { id: "delivery", label: "Delivery", note: states.delivery === "locked" ? "Opens after the charter" : "Milestones and savings" },
  ];
  const suggested = nextStep(idea, Boolean(management.actionable));
  // Once you're on the tab the next step points to, the tab itself is the next step.
  const next = suggested && suggested.tab === tab ? null : suggested;

  // The Idea Bank is open to everyone: they get the idea alone, without its review, charter or delivery.
  if (!idea.can_manage) return <AdminShell session={session} active="ideas" eyebrow={`${idea.reference} · ${idea.idea_type === "project" ? "Project" : "Kaizen"}`} title={idea.title}>
    <div className={styles.page}><div className={styles.panel}><Overview idea={idea} viewerId={session.user.id} organisation={session.tenant.name} onChanged={load} /></div></div>
  </AdminShell>;

  return <AdminShell session={session} active="ideas" eyebrow={`${idea.reference} · ${idea.idea_type === "project" ? "Project" : "Kaizen"}`} title={idea.title} actions={idea.status ? <IdeaStatusPill status={idea.status} /> : undefined}>
    <div className={styles.page}>
    <nav className={styles.steps} role="tablist" aria-label="Idea journey">
      {tabs.map((item, index) => {
        const state = states[item.id];
        const locked = state === "locked";
        return <button key={item.id} type="button" role="tab" id={`tab-${item.id}`} aria-controls="idea-panel" aria-selected={tab === item.id} data-state={state} disabled={locked} onClick={() => open(item.id)}>
          <span className={styles.marker} aria-hidden="true">{state === "done" ? <Check size={13} strokeWidth={3} /> : locked ? <LockKeyhole size={12} /> : index + 1}</span>
          <span className={styles.stepText}><strong>{item.label}</strong><small>{item.note}</small></span>
        </button>;
      })}
    </nav>

    {next ? <div className={styles.next} data-attention={next.tone === "warning" || next.tone === "action" ? "true" : undefined}>
      <p><strong>{next.title}</strong>{next.body ? <span>{next.body}</span> : null}</p>
      {next.tab ? <button type="button" onClick={() => open(next.tab as Tab)}>{next.action}<ArrowRight size={15} aria-hidden="true" /></button> : next.href ? <Link href={next.href}>{next.action}<ArrowRight size={15} aria-hidden="true" /></Link> : null}
    </div> : null}

    <div id="idea-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className={styles.panel}>
      {tab === "overview" ? <Overview idea={idea} viewerId={session.user.id} organisation={session.tenant.name} onChanged={load} /> : null}
      {tab === "approval" ? <div className={styles.stack}>
        {idea.can_manage ? <ApprovalSection management={management} /> : <div className={styles.sheet}><Section title="Approval route"><IdeaJourney approvalOnly stages={idea.approval_journey} submitted={Boolean(idea.submitted_at)} charterAvailable={idea.charter_available} charterSubmitted={idea.charter_submitted} /></Section></div>}
      </div> : null}
      {tab === "charter" ? (idea.project_id && states.charter !== "locked" ? <CharterEditor projectId={idea.project_id} embedded onOpenDelivery={() => { void load(); open("delivery"); }} /> : <Locked what="The charter" when="once the idea is approved" />) : null}
      {tab === "delivery" ? (idea.project_id && states.delivery !== "locked" ? <ProjectWorkspace projectId={idea.project_id} embedded /> : <Locked what="Delivery" when="after the charter is submitted" />) : null}
    </div>
    </div>
  </AdminShell>;
}

/** The idea itself: one sheet, sections divided by rules, hierarchy from type rather than colour. */
function Overview({ idea, viewerId, organisation, onChanged }: { idea: IdeaSummaryRecord; viewerId: string; organisation: string; onChanged: () => Promise<void> }) {
  const saving = Number(idea.estimated_annual_saving || 0);
  const avoidance = Number(idea.cost_avoidance || 0);
  const investment = Number(idea.investment_required || 0);
  const benefit = saving + avoidance;
  const anyHidden = !idea.shows_operational || !idea.shows_narrative || !idea.shows_contributor || !idea.shows_financials;
  return <div className={styles.sheet}>
    {idea.decision ? <div className={styles.stampSlot} data-below-ribbon={idea.project_status === "success" || undefined}><DecisionStamp decision={idea.decision} decidedAt={idea.decided_at} decidedBy={idea.decided_by} stage={idea.decided_stage} organisation={organisation} /></div> : null}
    {idea.shows_financials ? <dl className={styles.stats} aria-label="Value case">
      <Stat label="Annual saving" value={saving ? compactCurrency(saving, idea.financial_currency) : "Not set"} note={avoidance ? `+ ${compactCurrency(avoidance, idea.financial_currency)} cost avoidance` : undefined} />
      <Stat label="Investment" value={investment ? compactCurrency(investment, idea.financial_currency) : "None"} />
      <Stat label="Payback" value={benefit && investment ? paybackLabel(investment, benefit) : "Not calculated"} />
      <Stat label="Improves" value={idea.impacts?.length ? idea.impacts.map((impact) => impactLabels[impact] ?? impact).join(", ") : "Not set"} small />
    </dl> : <Section title="Value"><Hidden what="Financial estimates" inline /></Section>}

    <Section title="The case"><IdeaCase rows={caseRows(idea)} /></Section>

    <Section title="Details">
      <dl className={styles.facts}>
        <Fact label="Submitted by">{idea.shows_contributor ? <PersonLink userId={idea.submitter_user_id}>{idea.contributor ?? "Unknown"}</PersonLink> : null}</Fact>
        <Fact label="Submitted">{idea.submitted_at ? formatDate(idea.submitted_at) : "Not yet"}</Fact>
        <Fact label="Category">{[idea.category ?? "Unclassified", idea.shows_operational ? idea.subcategory : null].filter(Boolean).join(" · ")}</Fact>
        <Fact label="Site">{idea.shows_operational ? idea.site ?? "Not provided" : null}</Fact>
        <Fact label="Department">{idea.shows_operational ? idea.department ?? "Not provided" : null}</Fact>
      </dl>
    </Section>

    <div className={styles.columns}>
      <Section title="Team">
        <ul className={styles.people}>
          {teamPeople(idea).map((person) => <li key={person.user_id ?? person.name}><PersonAvatar name={person.name} userId={person.user_id} photoVersion={person.photo_version} /><div><strong><PersonLink userId={person.user_id}>{person.name}</PersonLink></strong><small>{person.role === "owner" ? "Owner" : "Team member"}</small></div></li>)}
        </ul>
        <JoinPanel idea={idea} onChanged={onChanged} />
        {idea.join_requests.length ? <JoinRequests ideaId={idea.id} requests={idea.join_requests} onChanged={onChanged} /> : null}
      </Section>
      <Section title="Endorsements"><IdeaEndorsements ideaId={idea.id} viewerId={viewerId} bare /></Section>
    </div>

    {idea.can_view_documents ? <Section title="Supporting documents"><IdeaAttachments ideaId={idea.id} editable={false} /></Section> : null}
    {anyHidden ? <p className={styles.note}><Shield size={14} aria-hidden="true" />Some details are shared only with the owner, approvers and Workspace Admins.</p> : null}
    {idea.project_status === "success" ? <CompletionRibbon /> : null}
  </div>;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return <section className={styles.section}><h2>{title}</h2>{children}</section>;
}

function Stat({ label, value, note, small = false }: { label: string; value: string; note?: string; small?: boolean }) {
  return <div className={styles.stat} data-small={small}><dt>{label}</dt><dd>{value}</dd>{note ? <small>{note}</small> : null}</div>;
}

function Locked({ what, when }: { what: string; when: string }) {
  return <div className={styles.locked}><LockKeyhole size={22} aria-hidden="true" /><p><strong>{what} opens {when}.</strong> You&apos;ll find it here, in this tab, when it&apos;s ready.</p></div>;
}

function tabStates(idea: IdeaSummaryRecord): Record<Tab, TabState> {
  const stopped = idea.status === "rejected" || idea.status === "withdrawn";
  const inApproval = idea.status === "submitted" || idea.status === "needs_correction";
  return {
    overview: idea.submitted_at ? "done" : "current",
    approval: !idea.submitted_at ? "locked" : stopped ? "stopped" : inApproval ? "current" : "done",
    charter: !idea.charter_available ? "locked" : idea.charter_submitted ? "done" : "current",
    delivery: idea.charter_submitted ? "current" : "locked",
  };
}

function approvalNote(idea: IdeaSummaryRecord, yourDecision: string | null) {
  if (yourDecision) return yourDecision;
  if (!idea.submitted_at) return "After you submit";
  if (idea.status === "rejected") return "Not approved";
  if (idea.status === "withdrawn") return "Withdrawn";
  if (idea.status === "needs_correction") return "Correction asked";
  if (idea.status === "submitted") return "In review";
  return "Approved";
}

/** One line on what happens next, with a button that opens the right tab. */
function nextStep(idea: IdeaSummaryRecord, decisionNeeded: boolean): { tone: string; title: string; body?: string; action: string; tab?: Tab; href?: string } | null {
  if (decisionNeeded) return { tone: "action", title: "Your decision is needed", body: "Read the idea, then approve, ask for a correction or reject.", action: "Review and decide", tab: "approval" };
  if (!idea.can_manage) return null;
  if (idea.status === "needs_correction") return { tone: "warning", title: "An approver asked for a correction", action: "Edit and resubmit", href: `/ideas/new/v2?resume=${idea.id}` };
  if (idea.status === "draft") return { tone: "info", title: "This idea is still a draft", action: "Continue draft", href: `/ideas/new/v2?resume=${idea.id}` };
  if (idea.status === "submitted") return { tone: "info", title: "With your approvers", body: "You'll be notified when they decide.", action: "See the route", tab: "approval" };
  if (idea.charter_available && !idea.charter_submitted) return { tone: "action", title: idea.status === "approved" ? "Approved. Next, the charter" : "Finish the charter to start delivery", body: "Most of it is filled in from the idea.", action: idea.status === "approved" ? "Start charter" : "Continue charter", tab: "charter" };
  if (idea.charter_submitted) return { tone: "success", title: "In delivery", body: "Track milestones and record monthly savings.", action: "Go to delivery", tab: "delivery" };
  return null;
}

function paybackLabel(investment: number, annualBenefit: number) {
  const months = investment / (annualBenefit / 12);
  return months < 1 ? "Under 1 month" : `${months.toFixed(1)} months`;
}
