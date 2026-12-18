"use client";

import { ArrowRight, CheckCircle2, Circle, Clock3, Forward, Pencil, Route, RotateCcw, Search, Send, ShieldCheck, Undo2, UserPlus, X, XCircle } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { PersonLink } from "@/components/ui/person-link";
import { SectionCard, StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import styles from "./idea-detail.module.css";
import { ReviewComments } from "./review-comments";

type ApprovalStage = { id: string; round_number: number; stage_order: number; level?: number | null; stage_name: string; assignee_name: string | null; assignee_email: string | null; assignee_user_id?: string | null; resolution_note?: string | null; sla_hours: number; status: string; decision_comment: string | null; due_at: string | null; actioned_at: string | null; is_actionable: boolean; origin?: string; is_reversible?: boolean };
type Delegate = { membership_id: string; display_name: string; email: string; status: "active" | "pending" };
const MIN_REASON = 10;
export type ManagedIdea = {
  id: string; status: string; submitter_name: string; submitter_user_id?: string | null; approval_stages: ApprovalStage[]; charter_available: boolean;
  charter: { status: string } | null; can_edit_charter: boolean; can_edit_idea: boolean; can_review_edit?: boolean; correction_reason: string | null; project_id: string | null;
};

/**
 * The parts of an idea only its owner, approvers and Workspace Admins see: what to do next,
 * the approval decision, the route with every recorded decision, and review comments.
 */
export function useIdeaManagement(ideaId: string, enabled: boolean, onChanged: () => void) {
  const [idea, setIdea] = useState<ManagedIdea | null>(null);
  const [decision, setDecision] = useState("");
  const [comment, setComment] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [commentsToConfirm, setCommentsToConfirm] = useState(0);
  const [commentsKey, setCommentsKey] = useState(0);
  const [delegate, setDelegate] = useState<Delegate | null>(null);

  const load = useCallback(async () => {
    const response = await apiRequest(`/ideas/${ideaId}`).catch(() => null);
    if (response?.ok) setIdea(await response.json() as ManagedIdea);
  }, [ideaId]);

  useEffect(() => { if (!enabled) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [enabled, load]);

  const actionable = idea?.approval_stages.find((stage) => stage.is_actionable) ?? null;

  const delegateTask = async (adding: boolean) => {
    if (!idea || !actionable || !delegate || comment.trim().length < MIN_REASON) return;
    setBusy(true); setError("");
    const failure = adding ? "The approver could not be added." : "The approval could not be delegated.";
    try {
      const response = await apiRequest(`/ideas/${idea.id}/approvals/${actionable.id}/${adding ? "add-approver" : "delegate"}`, { method: "POST", body: JSON.stringify({ membership_id: delegate.membership_id, reason: comment }) });
      const body = await response.json().catch(() => null) as ManagedIdea | { detail?: unknown } | null;
      const detail = (body as { detail?: unknown } | null)?.detail;
      if (!response.ok) throw new Error(errorText(detail, failure));
      setIdea(body as ManagedIdea);
      setNotice(adding ? `${delegate.display_name} has been added to this step. You both need to approve before it moves on.` : `Delegated to ${delegate.display_name}. They have been asked to decide, with your reason.`);
      setDecision(""); setComment(""); setDelegate(null);
      onChanged();
    } catch (caught) { setError(caught instanceof Error ? caught.message : failure); }
    finally { setBusy(false); }
  };

  const decide = async (acknowledgeComments = false) => {
    if (!idea || !actionable || !decision) return;
    if (decision === "delegate" || decision === "add_approver") return delegateTask(decision === "add_approver");
    setBusy(true); setError("");
    try {
      const response = await apiRequest(`/ideas/${idea.id}/approvals/${actionable.id}`, { method: "POST", body: JSON.stringify({ decision, comment, acknowledge_comments: acknowledgeComments }) });
      const body = await response.json().catch(() => null) as ManagedIdea | { detail?: unknown } | null;
      const detail = (body as { detail?: unknown } | null)?.detail;
      if (response.status === 409 && typeof detail === "object" && detail && (detail as { code?: string }).code === "comments_need_review") {
        setCommentsToConfirm((detail as { count?: number }).count ?? 1);
        setCommentsKey((value) => value + 1);
        return;
      }
      if (!response.ok) throw new Error(typeof detail === "string" ? detail : "The approval decision could not be saved.");
      setIdea(body as ManagedIdea);
      const after = body as ManagedIdea;
      setNotice(decision === "approve" ? "Approval recorded. The idea has moved to its next stage." : decision === "needs_correction" ? (after.status === "needs_correction" ? "Sent back to the submitter for correction, with your reason." : "Sent back to the previous approver for correction, with your reason.") : "Your decision and reason are recorded.");
      setDecision(""); setComment(""); setCommentsToConfirm(0); setCommentsKey((value) => value + 1);
      onChanged();
    } catch (caught) { setError(caught instanceof Error ? caught.message : "The approval decision could not be saved."); }
    finally { setBusy(false); }
  };

  const reverse = async (stage: ApprovalStage, reason: string) => {
    if (!idea) return false;
    setBusy(true); setError("");
    try {
      const response = await apiRequest(`/ideas/${idea.id}/approvals/${stage.id}/reverse`, { method: "POST", body: JSON.stringify({ reason }) });
      const body = await response.json().catch(() => null) as ManagedIdea | { detail?: unknown } | null;
      if (!response.ok) throw new Error(errorText((body as { detail?: unknown } | null)?.detail, "The decision could not be reversed."));
      setIdea(body as ManagedIdea);
      setNotice(`Decision reversed. ${stage.assignee_name ?? "The approver"} has been asked to decide again.`);
      onChanged();
      return true;
    } catch (caught) { setError(caught instanceof Error ? caught.message : "The decision could not be reversed."); return false; }
    finally { setBusy(false); }
  };

  return { idea, actionable, decision, setDecision, comment, setComment, busy, error, setError, notice, setNotice, commentsToConfirm, setCommentsToConfirm, commentsKey, decide, delegate, setDelegate, reverse };
}
export type IdeaManagement = ReturnType<typeof useIdeaManagement>;

/** The single most useful thing to do next on this idea, for whoever is looking at it. */
export function NextStepBanner({ management }: { management: IdeaManagement }) {
  const { idea, actionable } = management;
  if (!idea) return null;
  let tone: "action" | "warning" | "info" = "action";
  let title = ""; let body: ReactNode = ""; let action: ReactNode = null;
  if (actionable && actionable.origin === "returned") {
    tone = "warning"; title = `Sent back to you for correction: ${actionable.stage_name}`;
    body = `${(actionable.resolution_note ?? "").replace(/^Returned by /, "").replace(" for correction: ", " asks: ")} Edit the idea if needed, then approve it again.`;
    action = idea.can_review_edit ? <Link href={`/ideas/new/v2?resume=${idea.id}`}>Edit idea<Pencil size={16} aria-hidden="true" /></Link> : <a href="#approval">Review and decide<ArrowRight size={16} aria-hidden="true" /></a>;
  } else if (actionable) {
    title = `Your decision is needed: ${actionable.stage_name}`;
    body = actionable.due_at ? `Please decide by ${formatDate(actionable.due_at)}. Read the idea below, then record your decision.` : "Read the idea below, then record your decision.";
    action = <a href="#approval">Review and decide<ArrowRight size={16} aria-hidden="true" /></a>;
  } else if (idea.status === "needs_correction" && idea.can_edit_idea) {
    tone = "warning"; title = "An approver asked for a correction";
    body = idea.correction_reason || "Update the idea and resubmit it to continue approval.";
    action = <Link href={`/ideas/new/v2?resume=${idea.id}`}>Edit and resubmit<ArrowRight size={16} aria-hidden="true" /></Link>;
  } else if (idea.status === "draft" && idea.can_edit_idea) {
    tone = "info"; title = "This idea is still a draft";
    body = "Only you can see it. Finish it and submit it for approval.";
    action = <Link href={`/ideas/new/v2?resume=${idea.id}`}>Continue draft<ArrowRight size={16} aria-hidden="true" /></Link>;
  } else if (idea.charter_available && idea.status !== "charter_submitted" && idea.project_id) {
    const started = idea.status === "charter_in_progress" || Boolean(idea.charter);
    if (idea.can_edit_charter) {
      title = "Next step: project charter";
      body = started ? "Your charter is in progress. Finish and submit it to start delivery." : "This idea is approved. Complete the project charter to start delivery.";
      action = <Link href={`/projects/${idea.project_id}/charter`}>{started ? "Continue charter" : "Start charter"}<ArrowRight size={16} aria-hidden="true" /></Link>;
    } else {
      tone = "info"; title = "Approved, waiting for the project charter";
      body = <><PersonLink userId={idea.submitter_user_id}>{idea.submitter_name}</PersonLink> will complete the charter to start delivery.</>;
      action = <Link href={`/projects/${idea.project_id}/charter`}>View charter<ArrowRight size={16} aria-hidden="true" /></Link>;
    }
  } else if (idea.status === "charter_submitted" && idea.project_id) {
    tone = "info"; title = "In delivery";
    body = "Milestones, progress and monthly benefits are tracked in the project.";
    action = <Link href={`/projects/${idea.project_id}`}>Open project<ArrowRight size={16} aria-hidden="true" /></Link>;
  }
  if (!title) return null;
  return <section className={styles.nextStep} data-tone={tone} aria-label="Next step">
    <div><strong>{title}</strong><p>{body}</p></div>
    {action}
  </section>;
}

/** The decision form (for the assigned approver), the full route, and review comments. */
export function ApprovalSection({ management }: { management: IdeaManagement }) {
  const { idea, actionable, decision, setDecision, comment, setComment, busy, error, setError, notice, setNotice, commentsToConfirm, setCommentsToConfirm, commentsKey, decide, delegate, setDelegate, reverse } = management;
  const [reversing, setReversing] = useState<ApprovalStage | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const adding = decision === "add_approver";
  const delegating = decision === "delegate" || adding;
  const reasonShort = comment.trim().length < MIN_REASON;
  const canConfirm = Boolean(decision) && !busy && (delegating ? Boolean(delegate) && !reasonShort : decision === "approve" || Boolean(comment.trim()));
  if (!idea || !idea.approval_stages.length) return null;
  return <section id="approval" className={styles.approvalSection} aria-label="Approval">
    {notice ? <DismissibleNotice onDismiss={() => setNotice("")}>{notice}</DismissibleNotice> : null}
    {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    {actionable ? <SectionCard icon={<ShieldCheck size={17} />} title={`Your decision: ${actionable.stage_name}`} description="A correction, rejection or delegation needs a clear reason." meta={actionable.due_at ? `Due ${formatDate(actionable.due_at)}` : undefined} tinted>
      <div className={styles.decisionPanel}>
        <fieldset className={styles.decisionChoices}><legend className={styles.srOnly}>Decision</legend>
          <button type="button" data-choice="approve" data-selected={decision === "approve"} aria-pressed={decision === "approve"} onClick={() => setDecision("approve")}><CheckCircle2 size={18} /><span><strong>Approve</strong><small>Move to the next stage</small></span></button>
          <button type="button" data-choice="needs_correction" data-selected={decision === "needs_correction"} aria-pressed={decision === "needs_correction"} onClick={() => setDecision("needs_correction")}><RotateCcw size={18} /><span><strong>Needs correction</strong><small>Back to the previous approver</small></span></button>
          <button type="button" data-choice="reject" data-selected={decision === "reject"} aria-pressed={decision === "reject"} onClick={() => setDecision("reject")}><XCircle size={18} /><span><strong>Reject</strong><small>End this approval journey</small></span></button>
          <button type="button" data-choice="delegate" data-selected={delegating} aria-pressed={delegating} onClick={() => setDecision("delegate")}><Forward size={18} /><span><strong>Delegate</strong><small>Hand it to someone else</small></span></button>
          <button type="button" data-choice="add_approver" data-selected={adding} aria-pressed={adding} onClick={() => setDecision("add_approver")}><UserPlus size={18} /><span><strong>Add approver</strong><small>You both approve this step</small></span></button>
        </fieldset>
        {delegating ? <DelegatePicker ideaId={idea.id} stageId={actionable.id} chosen={delegate} onChoose={setDelegate} adding={adding} /> : null}
        <label>{adding ? "Why they should approve too" : decision === "delegate" ? "Reason for delegating" : "Decision comment"} {decision === "approve" ? <span>Optional</span> : <span>Required</span>}<textarea value={comment} onChange={(event) => setComment(event.target.value)} rows={3} placeholder={decision === "approve" ? "Record any conditions or guidance for the next stage." : adding ? "e.g. The investment needs Finance sign-off as well as mine." : delegating ? "Why this needs their decision, e.g. the investment is above your approval limit." : "Explain exactly what should be corrected or why the idea cannot proceed."} /></label>
        {delegating && comment.trim() && reasonShort ? <p className={styles.delegateHint}>Add a little more: at least {MIN_REASON} characters.</p> : null}
        <button className={styles.primaryButton} type="button" disabled={!canConfirm} onClick={() => void decide()}>{busy ? (adding ? "Adding" : delegating ? "Delegating" : "Recording decision") : adding ? `Add${delegate ? ` ${delegate.display_name}` : " approver"}` : delegating ? `Delegate${delegate ? ` to ${delegate.display_name}` : ""}` : "Confirm decision"}{adding ? <UserPlus size={16} /> : delegating ? <Forward size={16} /> : <Send size={16} />}</button>
        {idea.can_review_edit ? <EditPrompt ideaId={idea.id} title="Spotted something small?" text="Fix it yourself instead of sending it back. Every edit is logged." /> : null}
      </div>
    </SectionCard> : idea.can_review_edit ? <EditPrompt ideaId={idea.id} title="You can edit this idea" text="As an approver, you can make changes while it is in approval. Every edit is logged." /> : null}
    {reversing ? <SectionCard icon={<Undo2 size={17} />} title={`Reverse ${reversing.assignee_name ?? "this"}'s decision`} description={`${stageStatuses[reversing.status]?.label ?? reversing.status} at ${reversing.stage_name}. The step goes back to ${reversing.assignee_name ?? "the same approver"}; anything decided after it is undone.`} tinted>
      <div className={styles.decisionPanel}>
        {idea.status === "approved" || idea.status === "charter_in_progress" ? <p className={styles.delegateHint}>The idea goes back into approval. Its project leaves the portfolio until it is approved again; the draft charter is kept.</p> : null}
        <label>Reason for reversing <span>Required</span><textarea value={reverseReason} rows={3} onChange={(event) => setReverseReason(event.target.value)} placeholder="e.g. Approved by mistake; the approver asked for it to be reopened." /></label>
        {reverseReason.trim() && reverseReason.trim().length < MIN_REASON ? <p className={styles.delegateHint}>Add a little more: at least {MIN_REASON} characters.</p> : null}
        <div className={styles.reverseActions}>
          <button type="button" className={styles.secondaryButton} onClick={() => { setReversing(null); setReverseReason(""); }}>Cancel</button>
          <button type="button" className={styles.primaryButton} disabled={busy || reverseReason.trim().length < MIN_REASON} onClick={() => void reverse(reversing, reverseReason.trim()).then((done) => { if (done) { setReversing(null); setReverseReason(""); } })}>{busy ? "Reversing" : "Reverse decision"}<Undo2 size={16} /></button>
        </div>
      </div>
    </SectionCard> : null}
    <SectionCard icon={<Route size={17} />} title="Approval route and decisions" meta={routeSummary(idea.approval_stages)}>
      <RouteTable stages={idea.approval_stages} onReverse={(stage) => { setReversing(stage); setReverseReason(""); }} />
    </SectionCard>
    <div className={styles.reviewComments}><ReviewComments ideaId={idea.id} refreshKey={commentsKey} /></div>
    <ConfirmDialog open={commentsToConfirm > 0} tone="default" title="Some comments have no reply from you" description={`${commentsToConfirm} review comment${commentsToConfirm === 1 ? " is" : "s are"} still waiting for your reply. You can reply first, or record your decision anyway.`} confirmLabel="Record decision anyway" busyLabel="Recording decision" busy={busy} onClose={() => setCommentsToConfirm(0)} onConfirm={() => void decide(true)} />
  </section>;
}

/** Invites an approver to edit the idea directly rather than send it back. */
function EditPrompt({ ideaId, title, text }: { ideaId: string; title: string; text: string }) {
  return <div className={styles.editPrompt}>
    <span><strong>{title}</strong>{text}</span>
    <Link className={styles.secondaryButton} href={`/ideas/new/v2?resume=${ideaId}`}><Pencil size={16} aria-hidden="true" />Edit idea</Link>
  </div>;
}

/** Search people this approver can hand the task to. */
function DelegatePicker({ ideaId, stageId, chosen, onChoose, adding = false }: { ideaId: string; stageId: string; chosen: Delegate | null; onChoose: (person: Delegate | null) => void; adding?: boolean }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Delegate[]>([]);
  const [state, setState] = useState<"idle" | "done" | "error">("idle");
  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) return;
    const timer = window.setTimeout(async () => {
      try {
        const response = await apiRequest(`/ideas/${ideaId}/approvals/${stageId}/delegates?query=${encodeURIComponent(term)}`);
        if (!response.ok) { setState("error"); return; }
        setResults(await response.json() as Delegate[]); setState("done");
      } catch { setState("error"); }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [ideaId, query, stageId]);
  const short = query.trim().length < 2;
  if (chosen) return <div className={styles.delegateChosen}>
    <span><strong>{chosen.display_name}</strong><small>{chosen.email}{chosen.status === "pending" ? " · Invited, not signed in yet" : ""}</small></span>
    <button type="button" onClick={() => onChoose(null)}>Change</button>
  </div>;
  return <div className={styles.delegatePick}>
    <label htmlFor="delegate-search">{adding ? "Add as approver" : "Delegate to"}</label>
    <div className={styles.delegateSearch}>
      <Search size={15} aria-hidden="true" />
      <input id="delegate-search" value={query} autoComplete="off" placeholder="Name or email" onChange={(event) => setQuery(event.target.value)} />
      {query ? <button type="button" aria-label="Clear search" onClick={() => setQuery("")}><X size={14} aria-hidden="true" /></button> : null}
    </div>
    {!short && state === "done" && results.length ? <ul className={styles.delegateResults} role="listbox" aria-label="People you can delegate to">{results.map((person) => <li key={person.membership_id}><button type="button" role="option" aria-selected={false} onClick={() => { onChoose(person); setQuery(""); setResults([]); }}>
      <strong>{person.display_name}</strong><small>{person.email}{person.status === "pending" ? " · Invited, not signed in yet" : ""}</small>
    </button></li>)}</ul> : null}
    <p className={styles.delegateHint} aria-live="polite">{state === "error" ? "People search is unavailable. Check the connection, then try again." : !short && state === "done" && !results.length ? "No one found. People already on this step, and the submitter, can't be chosen." : adding ? "They get the idea with your reason. The step completes once you and they have both approved." : "They get the idea with your reason and decide in your place. You can't take it back afterwards."}</p>
  </div>;
}

/** One row per step; the latest round is shown and earlier rounds fold away beneath it. */
function RouteTable({ stages, onReverse }: { stages: ApprovalStage[]; onReverse: (stage: ApprovalStage) => void }) {
  const latest = Math.max(...stages.map((stage) => stage.round_number));
  const current = stages.filter((stage) => stage.round_number === latest);
  const earlier = stages.filter((stage) => stage.round_number < latest);
  return <div className={styles.routeWrap}>
    <StageTable stages={current} caption={latest > 1 ? `Round ${latest}` : "Approval route"} onReverse={onReverse} />
    {earlier.length ? <details className={styles.earlierRounds}>
      <summary>Earlier rounds ({latest - 1})</summary>
      {Array.from({ length: latest - 1 }, (_, index) => latest - 1 - index).map((round) => <StageTable key={round} caption={`Round ${round}`} stages={earlier.filter((stage) => stage.round_number === round)} />)}
    </details> : null}
  </div>;
}

function StageTable({ stages, caption, onReverse }: { stages: ApprovalStage[]; caption: string; onReverse?: (stage: ApprovalStage) => void }) {
  const ordersByLevel = new Map<number, Set<number>>();
  for (const stage of stages) if (stage.level != null) ordersByLevel.set(stage.level, (ordersByLevel.get(stage.level) ?? new Set()).add(stage.stage_order));
  const parallel = new Set([...ordersByLevel].filter(([, orders]) => orders.size > 1).map(([level]) => level));
  return <table className={styles.routeTable}>
    <caption className={styles.srOnly}>{caption}</caption>
    <thead><tr><th scope="col">Step</th><th scope="col">Approver</th><th scope="col">Decision</th><th scope="col">Date</th><th scope="col">Comment</th></tr></thead>
    <tbody>{[...stages].sort((a, b) => a.stage_order - b.stage_order).map((stage) => {
      const delegatedNote = stage.status === "delegated" ? `${stage.resolution_note ?? "Delegated."} Reason: ${stage.decision_comment ?? ""}` : null;
      const arrivedByHandoff = stage.origin && stage.origin !== "route" && !stage.decision_comment ? stage.resolution_note : null;
      const reversedNote = stage.status === "reversed" ? [stage.decision_comment, stage.resolution_note].filter(Boolean).join(" · ") : null;
      const note = reversedNote || delegatedNote || stage.decision_comment || arrivedByHandoff || (["skipped", "reassigned", "superseded", "cancelled"].includes(stage.status) ? stage.resolution_note : null);
      return <tr key={stage.id} data-status={stage.status}>
        <th scope="row" data-label="Step"><span className={styles.stepNo}>{stage.level ?? stage.stage_order}</span>{stage.stage_name}{parallel.has(stage.level ?? -1) ? <small>Runs in parallel with the other step {stage.level}</small> : null}</th>
        <td data-label="Approver">{stage.assignee_name ? <><PersonLink userId={stage.assignee_user_id}>{stage.assignee_name}</PersonLink><small>{stage.assignee_email}</small></> : <span className={styles.muted}>Assigned when this step starts</span>}</td>
        <td data-label="Decision"><StageStatusPill status={stage.status} />{stage.origin && stage.origin !== "route" ? <small>{originLabels[stage.origin] ?? ""}</small> : null}{stage.is_reversible && onReverse ? <button type="button" className={styles.reverseButton} onClick={() => onReverse(stage)}><Undo2 size={13} aria-hidden="true" />Reverse</button> : null}</td>
        <td data-label="Date">{stage.actioned_at ? formatDate(stage.actioned_at) : stage.due_at ? `Due ${formatDate(stage.due_at)}` : <span className={styles.muted}>{stage.sla_hours} h target</span>}</td>
        <td data-label="Comment">{note ? <span className={styles.comment}>{note}</span> : <span className={styles.muted}>None</span>}</td>
      </tr>;
    })}</tbody>
  </table>;
}

function routeSummary(stages: ApprovalStage[]) {
  const latest = Math.max(...stages.map((stage) => stage.round_number));
  const current = stages.filter((stage) => stage.round_number === latest && !["reassigned", "superseded", "delegated", "reversed", "cancelled"].includes(stage.status));
  const approved = current.filter((stage) => stage.status === "approve").length;
  return `${approved} of ${current.length} step${current.length === 1 ? "" : "s"} approved${latest > 1 ? ` · round ${latest}` : ""}`;
}

const stageStatuses: Record<string, { label: string; tone: "neutral" | "info" | "success" | "warning" | "danger"; Icon: typeof Circle }> = { waiting: { label: "Upcoming", tone: "neutral", Icon: Circle }, pending: { label: "Pending", tone: "warning", Icon: Clock3 }, approve: { label: "Approved", tone: "success", Icon: CheckCircle2 }, needs_correction: { label: "Correction requested", tone: "warning", Icon: RotateCcw }, reject: { label: "Rejected", tone: "danger", Icon: XCircle }, cancelled: { label: "Not reached", tone: "neutral", Icon: Circle }, skipped: { label: "Skipped", tone: "neutral", Icon: Circle }, superseded: { label: "Closed by another approver", tone: "neutral", Icon: Circle }, reassigned: { label: "Reassigned", tone: "neutral", Icon: RotateCcw }, delegated: { label: "Delegated", tone: "info", Icon: Forward }, reversed: { label: "Reversed by admin", tone: "neutral", Icon: Undo2 } };
const originLabels: Record<string, string> = { delegated: "Delegated to them", added: "Added approver", returned: "Returned for correction", reopened: "Reopened by admin" };
function errorText(detail: unknown, fallback: string) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return String((detail[0] as { msg?: string })?.msg ?? "").replace(/^Value error, /, "") || fallback;
  return fallback;
}
function StageStatusPill({ status }: { status: string }) { const entry = stageStatuses[status] ?? { label: status, tone: "neutral" as const, Icon: Circle }; return <StatusPill tone={entry.tone} icon={<entry.Icon size={14} aria-hidden="true" />}>{entry.label}</StatusPill>; }
function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(new Date(value)); }
