"use client";

import { ArrowRight, CalendarClock, Check, ClipboardCheck, FileClock, Lightbulb, Pause, Play, PlayCircle, Plus, RefreshCw, RotateCcw, Trash2 } from "lucide-react";
import Image from "next/image";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppFrame } from "@/components/admin/admin-shell";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { lifecycleStage, type LifecycleStep } from "@/components/ui/lifecycle-nav";
import { apiRequest, type SessionIdentity } from "@/lib/api";
import { canContribute } from "@/lib/roles";
import { DashboardCharts, DashboardFilters, DashboardKpis, DashboardOverview, type Board, type Dashboard, type DashboardFilter, type RecentIdea } from "./home-dashboard";
import styles from "./home.module.css";

type IdeaSummary = { id: string; reference: string; title: string; idea_type: string; status: string; submitted_at: string | null; updated_at: string; current_stage: string | null; charter_available: boolean; charter_status: string | null; can_edit_idea: boolean; can_delete_draft: boolean; correction_reason: string | null; project_id?: string | null };
type ApprovalItem = { idea_id: string; reference: string; title: string; idea_type: string; stage_id: string; stage_name: string; submitted_by: string; submitted_at: string | null; due_at: string | null };
type HomeSummary = { ideas: IdeaSummary[]; approval_items: ApprovalItem[] };

const statusCopy: Record<string, { label: string; detail: string }> = {
  draft: { label: "Draft", detail: "Continue shaping this idea" },
  submitted: { label: "In approval", detail: "Waiting for the approval route" },
  needs_correction: { label: "Needs correction", detail: "Review the approver’s comments" },
  rejected: { label: "Rejected", detail: "Approval has ended" },
  approved: { label: "Approved", detail: "Charter is ready to complete" },
  charter_in_progress: { label: "Charter in progress", detail: "Finish and submit the charter" },
  charter_submitted: { label: "In delivery", detail: "Track milestones and benefits" },
  withdrawn: { label: "Withdrawn", detail: "This idea is no longer active" },
};

export function HomeWorkspace() {
  const router = useRouter();
  const [session, setSession] = useState<SessionIdentity | null>(null);
  const readOnly = session ? !canContribute(session.roles) : false;
  const [summary, setSummary] = useState<HomeSummary | null>(null);
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [filter, setFilter] = useState<DashboardFilter>({});
  const [board, setBoard] = useState<Board | null>(null);
  const [recent, setRecent] = useState<RecentIdea[]>([]);
  const [loadedAt, setLoadedAt] = useState(0);
  const [error, setError] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<IdeaSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  const loadWorkspace = useCallback(async () => {
    setError("");
    try {
      const [sessionResponse, summaryResponse] = await Promise.all([apiRequest("/auth/session"), apiRequest("/ideas/home-summary")]);
      if (sessionResponse.status === 401 || summaryResponse.status === 401) { router.replace("/sign-in"); return; }
      if (!sessionResponse.ok || !summaryResponse.ok) throw new Error();
      setSession((await sessionResponse.json()) as SessionIdentity);
      setSummary((await summaryResponse.json()) as HomeSummary);
      setLoadedAt(Date.now());
    } catch { setError("Your workspace could not be reached. Check the service connection, then retry."); }
    // The organisation dashboard is a nice-to-have: Home still works if any part can't load.
    apiRequest("/ideas").then(async (response) => {
      if (!response.ok) return;
      const ideas = await response.json() as RecentIdea[];
      setRecent(ideas.filter((idea) => idea.submitted_at).sort((a, b) => (b.submitted_at ?? "").localeCompare(a.submitted_at ?? "")).slice(0, 5));
    }).catch(() => undefined);
  }, [router]);

  useEffect(() => { const timer = window.setTimeout(() => void loadWorkspace(), 0); return () => window.clearTimeout(timer); }, [loadWorkspace]);

  // The dashboard and leaderboard follow the chosen site, financial year and month.
  useEffect(() => {
    const query = new URLSearchParams();
    if (filter.financial_year) query.set("financial_year", String(filter.financial_year));
    if (filter.site_id) query.set("site_id", filter.site_id);
    if (filter.month) query.set("month", filter.month);
    let active = true;
    apiRequest(`/ideas/dashboard${query.size ? `?${query}` : ""}`).then(async (response) => { if (response.ok && active) setDashboard(await response.json() as Dashboard); }).catch(() => undefined);
    apiRequest(`/ideas/leaderboard${filter.financial_year ? `?financial_year=${filter.financial_year}` : ""}`).then(async (response) => { if (response.ok && active) setBoard(await response.json() as Board); }).catch(() => undefined);
    return () => { active = false; };
  }, [filter]);

  const editableIdeas = useMemo(() => summary?.ideas.filter((idea) => idea.can_edit_idea) ?? [], [summary]);
  const publishedIdeas = useMemo(() => summary?.ideas.filter((idea) => !idea.can_edit_idea) ?? [], [summary]);

  const deleteDraft = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const response = await apiRequest(`/ideas/${deleteTarget.id}`, { method: "DELETE" });
      if (!response.ok) throw new Error();
      setSummary((current) => current ? { ...current, ideas: current.ideas.filter((idea) => idea.id !== deleteTarget.id) } : current);
      setDeleteTarget(null);
    } catch { setError("The draft could not be deleted. It may have already moved into review."); }
    finally { setDeleting(false); }
  };

  if (!session || !summary) return <main className={styles.loading} aria-label="Loading your TRANSPIRE workspace">{error ? <div className={styles.loadError} role="alert"><strong>We could not open your workspace.</strong><p>{error}</p><button type="button" onClick={() => void loadWorkspace()}><RefreshCw size={15} />Retry</button></div> : <><div className={styles.loadingMark} /><span>Preparing your workspace</span></>}</main>;

  const firstName = session.user.display_name.split(" ")[0];
  const hasSubmitted = summary.ideas.some((idea) => idea.submitted_at);

  return <AppFrame session={session} active="home">
    <div className={styles.page}>
      {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}

      <section className={styles.hero} aria-labelledby="home-title">
        <div className={styles.heroText}>
          <p className={styles.tagline}>Ideate. Transform. Inspire.</p>
          <h1 id="home-title">Welcome back, {firstName}.</h1>
          <p>{readOnly ? "See what colleagues are improving and how it adds up across the organisation." : hasSubmitted ? "Every improvement starts with something you noticed. What will you share next?" : "Your idea can make a difference. Share something you've noticed and we'll help you shape it."}</p>
          <div className={styles.heroActions}>
            {readOnly ? null : <Link className={styles.primaryAction} href="/ideas/new/v2"><Plus size={17} aria-hidden="true" />Submit an idea</Link>}
            {readOnly ? <Link className={styles.primaryAction} href="/ideas"><Lightbulb size={16} aria-hidden="true" />Browse the Idea Bank</Link> : null}
          </div>
        </div>
        <InspirationVideo />
        <span className={styles.stageStripe} aria-hidden="true"><i data-stage="idea" /><i data-stage="approval" /><i data-stage="charter" /><i data-stage="delivery" /><i data-stage="impact" /></span>
      </section>


      {editableIdeas.length ? <section className={styles.editableSection} aria-labelledby="work-in-progress-heading"><header className={styles.sectionHeader}><h2 id="work-in-progress-heading">Continue where you left off</h2><span>{editableIdeas.length} need{editableIdeas.length === 1 ? "s" : ""} your attention</span></header><div className={styles.editableList}>{editableIdeas.map((idea) => <article key={idea.id} data-status={idea.status}><span className={styles.editableIcon}>{idea.status === "needs_correction" ? <RotateCcw size={17} /> : <FileClock size={17} />}</span><div><small>{idea.reference} · Updated {formatDate(idea.updated_at)}</small><h3>{idea.title}</h3><p>{idea.status === "needs_correction" ? idea.correction_reason || "An approver requested clarification before review can continue." : "Saved as a draft. Submit it when the case is ready."}</p></div><div className={styles.editableActions}><Link href={`/ideas/new/v2?resume=${idea.id}`}>{idea.status === "needs_correction" ? "Edit and resubmit" : "Resume draft"}<ArrowRight size={15} /></Link>{idea.can_delete_draft ? <button type="button" onClick={() => setDeleteTarget(idea)}><Trash2 size={15} />Delete</button> : null}</div></article>)}</div></section> : null}

      {summary.approval_items.length ? <section className={styles.assigned} aria-labelledby="approvals-heading">
        <header className={styles.sectionHeader}><h2 id="approvals-heading">Waiting for your decision</h2><Link href="/notifications#assigned">Open Inbox <ArrowRight size={15} /></Link></header>
        <div className={styles.approvalList}>{summary.approval_items.map((item) => <Link href={`/ideas/${item.idea_id}#approval`} key={item.stage_id} data-overdue={Boolean(item.due_at && new Date(item.due_at).getTime() < loadedAt)}><span className={styles.approvalIcon}><ClipboardCheck size={16} /></span><div><small>{item.reference} · {item.stage_name}</small><h3>{item.title}</h3><p>Submitted by {item.submitted_by}</p><span><CalendarClock size={13} />{item.due_at ? `Due ${formatDate(item.due_at)}` : "Review requested"}</span></div><ArrowRight size={16} /></Link>)}</div>
      </section> : null}

      <section id="my-ideas" className={styles.ideaSection} aria-labelledby="my-ideas-heading">
          <header className={styles.sectionHeader}><h2 id="my-ideas-heading">My ideas</h2></header>
          {publishedIdeas.length ? <div className={styles.ideaTable}><table><thead><tr><th>Idea</th><th>Stage</th><th>Updated</th><th>Next step</th></tr></thead><tbody>{publishedIdeas.map((idea) => {
            const status = statusCopy[idea.status] ?? { label: idea.status, detail: "Review current activity" };
            const next = nextStep(idea);
            return <tr key={idea.id}>
              <td><span>{idea.reference} · {idea.idea_type === "project" ? "Project" : "Kaizen"}</span><Link className={styles.ideaLink} href={`/ideas/${idea.id}`}>{idea.title}</Link></td>
              <td><StageDots stage={lifecycleStage(idea.status)} stopped={idea.status === "rejected" || idea.status === "withdrawn"} /><span className={styles.status} data-status={idea.status}>{status.label}</span><small>{idea.status === "submitted" && idea.current_stage ? idea.current_stage : status.detail}</small></td>
              <td>{formatDate(idea.updated_at)}</td>
              <td>{next ? <Link className={styles.nextLink} data-primary={next.primary} href={next.href}>{next.label}<ArrowRight size={14} aria-hidden="true" /></Link> : <span className={styles.muted}>No action</span>}</td>
            </tr>;
          })}</tbody></table></div> : <div className={styles.emptyState}><Lightbulb size={22} aria-hidden="true" />{readOnly ? <><h3>You have view-only access.</h3><p>Browse shared ideas and project progress. Ask a Workspace Admin if you need to submit ideas.</p><Link href="/ideas">Browse the Idea Bank</Link></> : <><h3>{editableIdeas.length ? "No ideas are in review yet." : "Your first improvement starts with what you notice."}</h3><p>{editableIdeas.length ? "Resume a draft above and submit it when the case is ready." : "Capture the problem, the change, and the outcome you believe is possible. It takes about ten minutes."}</p><Link href={editableIdeas.length ? `/ideas/new/v2?resume=${editableIdeas[0].id}` : "/ideas/new/v2"}>{editableIdeas.length ? "Resume your draft" : "Submit your first idea"}</Link>{editableIdeas.length ? null : <Link className={styles.emptyGuide} href="/learn/submit-an-idea?play=1"><PlayCircle size={15} aria-hidden="true" />New here? Watch how · 4 min</Link>}</>}</div>}
        </section>

      {dashboard ? <section className={styles.dashboard} aria-labelledby="dashboard-heading">
        <header className={styles.sectionHeader}><h2 id="dashboard-heading">Across the organisation <span>{dashboard.period_label}</span></h2><DashboardFilters dashboard={dashboard} value={filter} onChange={setFilter} /></header>
        <DashboardKpis dashboard={dashboard} />
        <DashboardOverview dashboard={dashboard} />
        <DashboardCharts dashboard={dashboard} board={board} recent={recent} />
      </section> : null}

    </div>
    <ConfirmDialog open={Boolean(deleteTarget)} title="Delete this draft?" description={`${deleteTarget?.reference ?? "This draft"} will be permanently removed. Submitted ideas and correction requests cannot be deleted.`} confirmLabel="Delete draft" busyLabel="Deleting draft" onClose={() => setDeleteTarget(null)} onConfirm={() => void deleteDraft()} busy={deleting} />
  </AppFrame>;
}

/** The decorative bulb film from the landing page, with a pause control because it loops. */
function InspirationVideo() {
  const video = useRef<HTMLVideoElement>(null);
  const [playing, setPlaying] = useState(true);
  useEffect(() => {
    const element = video.current;
    if (!element) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { element.pause(); const timer = window.setTimeout(() => setPlaying(false), 0); return () => window.clearTimeout(timer); }
    void element.play().catch(() => setPlaying(false));
  }, []);
  const toggle = () => { const element = video.current; if (!element) return; if (element.paused) { void element.play(); setPlaying(true); } else { element.pause(); setPlaying(false); } };
  return <div className={styles.heroMedia}>
    <div aria-hidden="true" className={styles.heroFrame}>
      <Image src="/brand/transpire-hero.png" alt="" fill sizes="(max-width: 48rem) 100vw, 40vw" priority />
      <video ref={video} muted loop playsInline preload="metadata" poster="/brand/transpire-hero.png"><source src="/video/transpire-bulb.mp4" type="video/mp4" /></video>
    </div>
    <button type="button" className={styles.motion} onClick={toggle} aria-label={playing ? "Pause background film" : "Play background film"}>{playing ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}</button>
  </div>;
}

function StageDots({ stage, stopped }: { stage: LifecycleStep; stopped: boolean }) {
  const order: LifecycleStep[] = ["idea", "approval", "charter", "project"];
  const reached = order.indexOf(stage);
  const names = { idea: "Idea", approval: "Approval", charter: "Charter", project: "Delivery" };
  return <span className={styles.dots} role="img" aria-label={`${names[stage]} stage${stopped ? ", stopped" : ""}`}>
    {order.map((step, index) => <i key={step} data-stage={step} data-state={index < reached ? "done" : index === reached ? (stopped ? "stopped" : "current") : "upcoming"} title={names[step]}>{index < reached ? <Check size={9} /> : null}</i>)}
  </span>;
}

function nextStep(idea: IdeaSummary): { label: string; href: string; primary: boolean } | null {
  if (idea.status === "submitted") return { label: "Track approval", href: `/ideas/${idea.id}#approval`, primary: false };
  if (idea.status === "approved" || idea.status === "charter_in_progress") return idea.project_id ? { label: idea.status === "approved" ? "Start charter" : "Continue charter", href: `/projects/${idea.project_id}/charter`, primary: true } : null;
  if (idea.status === "charter_submitted") return idea.project_id ? { label: "Open project", href: `/projects/${idea.project_id}`, primary: false } : null;
  if (idea.status === "rejected") return { label: "See why", href: `/ideas/${idea.id}#approval`, primary: false };
  return null;
}

function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(new Date(value)); }
