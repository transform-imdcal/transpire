"use client";

import { ArrowRight, CheckCircle2, Circle, Clock3, Route, RotateCcw, Send, ShieldCheck, XCircle } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SectionCard, StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import styles from "./idea-detail.module.css";
import { ReviewComments } from "./review-comments";

type ApprovalStage = { id: string; round_number: number; stage_order: number; stage_name: string; assignee_name: string | null; assignee_email: string | null; resolution_note?: string | null; sla_hours: number; status: string; decision_comment: string | null; due_at: string | null; actioned_at: string | null; is_actionable: boolean };
export type ManagedIdea = {
  id: string; status: string; submitter_name: string; approval_stages: ApprovalStage[]; charter_available: boolean;
  charter: { status: string } | null; can_edit_charter: boolean; can_edit_idea: boolean; correction_reason: string | null; project_id: string | null;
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

  const load = useCallback(async () => {
    const response = await apiRequest(`/ideas/${ideaId}`).catch(() => null);
    if (response?.ok) setIdea(await response.json() as ManagedIdea);
  }, [ideaId]);

  useEffect(() => { if (!enabled) return; const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [enabled, load]);

  const actionable = idea?.approval_stages.find((stage) => stage.is_actionable) ?? null;

  const decide = async (acknowledgeComments = false) => {
    if (!idea || !actionable || !decision) return;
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
      setNotice(decision === "approve" ? "Approval recorded. The idea has moved to its next stage." : "Your decision and reason are recorded.");
      setDecision(""); setComment(""); setCommentsToConfirm(0); setCommentsKey((value) => value + 1);
      onChanged();
    } catch (caught) { setError(caught instanceof Error ? caught.message : "The approval decision could not be saved."); }
    finally { setBusy(false); }
  };

  return { idea, actionable, decision, setDecision, comment, setComment, busy, error, setError, notice, setNotice, commentsToConfirm, setCommentsToConfirm, commentsKey, decide };
}
export type IdeaManagement = ReturnType<typeof useIdeaManagement>;

/** The single most useful thing to do next on this idea, for whoever is looking at it. */
export function NextStepBanner({ management }: { management: IdeaManagement }) {
  const { idea, actionable } = management;
  if (!idea) return null;
  let tone: "action" | "warning" | "info" = "action";
  let title = ""; let body = ""; let action: ReactNode = null;
  if (actionable) {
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
      body = `${idea.submitter_name} will complete the charter to start delivery.`;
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
  const { idea, actionable, decision, setDecision, comment, setComment, busy, error, setError, notice, setNotice, commentsToConfirm, setCommentsToConfirm, commentsKey, decide } = management;
  if (!idea || !idea.approval_stages.length) return null;
  return <section id="approval" className={styles.approvalSection} aria-label="Approval">
    {notice ? <DismissibleNotice onDismiss={() => setNotice("")}>{notice}</DismissibleNotice> : null}
    {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
    {actionable ? <SectionCard icon={<ShieldCheck size={17} />} title={`Your decision: ${actionable.stage_name}`} description="A correction or rejection needs a clear reason for the submitter." meta={actionable.due_at ? `Due ${formatDate(actionable.due_at)}` : undefined} tinted>
      <div className={styles.decisionPanel}>
        <fieldset className={styles.decisionChoices}><legend className={styles.srOnly}>Decision</legend>
          <button type="button" data-choice="approve" data-selected={decision === "approve"} aria-pressed={decision === "approve"} onClick={() => setDecision("approve")}><CheckCircle2 size={18} /><span><strong>Approve</strong><small>Move to the next stage</small></span></button>
          <button type="button" data-choice="needs_correction" data-selected={decision === "needs_correction"} aria-pressed={decision === "needs_correction"} onClick={() => setDecision("needs_correction")}><RotateCcw size={18} /><span><strong>Needs correction</strong><small>Return with a reason</small></span></button>
          <button type="button" data-choice="reject" data-selected={decision === "reject"} aria-pressed={decision === "reject"} onClick={() => setDecision("reject")}><XCircle size={18} /><span><strong>Reject</strong><small>End this approval journey</small></span></button>
        </fieldset>
        <label>Decision comment {decision === "approve" ? <span>Optional</span> : <span>Required</span>}<textarea value={comment} onChange={(event) => setComment(event.target.value)} rows={3} placeholder={decision === "approve" ? "Record any conditions or guidance for the next stage." : "Explain exactly what should be corrected or why the idea cannot proceed."} /></label>
        <button className={styles.primaryButton} type="button" disabled={!decision || (decision !== "approve" && !comment.trim()) || busy} onClick={() => void decide()}>{busy ? "Recording decision" : "Confirm decision"}<Send size={16} /></button>
      </div>
    </SectionCard> : null}
    <SectionCard icon={<Route size={17} />} title="Approval route and decisions" meta={routeSummary(idea.approval_stages)}>
      <RouteTable stages={idea.approval_stages} />
    </SectionCard>
    <div className={styles.reviewComments}><ReviewComments ideaId={idea.id} refreshKey={commentsKey} /></div>
    <ConfirmDialog open={commentsToConfirm > 0} tone="default" title="Some comments have no reply from you" description={`${commentsToConfirm} review comment${commentsToConfirm === 1 ? " is" : "s are"} still waiting for your reply. You can reply first, or record your decision anyway.`} confirmLabel="Record decision anyway" busyLabel="Recording decision" busy={busy} onClose={() => setCommentsToConfirm(0)} onConfirm={() => void decide(true)} />
  </section>;
}

/** One row per step; the latest round is shown and earlier rounds fold away beneath it. */
function RouteTable({ stages }: { stages: ApprovalStage[] }) {
  const latest = Math.max(...stages.map((stage) => stage.round_number));
  const current = stages.filter((stage) => stage.round_number === latest);
  const earlier = stages.filter((stage) => stage.round_number < latest);
  return <div className={styles.routeWrap}>
    <StageTable stages={current} caption={latest > 1 ? `Round ${latest}` : "Approval route"} />
    {earlier.length ? <details className={styles.earlierRounds}>
      <summary>Earlier rounds ({latest - 1})</summary>
      {Array.from({ length: latest - 1 }, (_, index) => latest - 1 - index).map((round) => <StageTable key={round} caption={`Round ${round}`} stages={earlier.filter((stage) => stage.round_number === round)} />)}
    </details> : null}
  </div>;
}

function StageTable({ stages, caption }: { stages: ApprovalStage[]; caption: string }) {
  return <table className={styles.routeTable}>
    <caption className={styles.srOnly}>{caption}</caption>
    <thead><tr><th scope="col">Step</th><th scope="col">Approver</th><th scope="col">Decision</th><th scope="col">Date</th><th scope="col">Comment</th></tr></thead>
    <tbody>{[...stages].sort((a, b) => a.stage_order - b.stage_order).map((stage) => {
      const note = stage.decision_comment || (["skipped", "reassigned", "superseded"].includes(stage.status) ? stage.resolution_note : null);
      return <tr key={stage.id} data-status={stage.status}>
        <th scope="row" data-label="Step"><span className={styles.stepNo}>{stage.stage_order}</span>{stage.stage_name}</th>
        <td data-label="Approver">{stage.assignee_name ? <>{stage.assignee_name}<small>{stage.assignee_email}</small></> : <span className={styles.muted}>Assigned when this step starts</span>}</td>
        <td data-label="Decision"><StageStatusPill status={stage.status} /></td>
        <td data-label="Date">{stage.actioned_at ? formatDate(stage.actioned_at) : stage.due_at ? `Due ${formatDate(stage.due_at)}` : <span className={styles.muted}>{stage.sla_hours} h target</span>}</td>
        <td data-label="Comment">{note ? <span className={styles.comment}>{note}</span> : <span className={styles.muted}>None</span>}</td>
      </tr>;
    })}</tbody>
  </table>;
}

function routeSummary(stages: ApprovalStage[]) {
  const latest = Math.max(...stages.map((stage) => stage.round_number));
  const current = stages.filter((stage) => stage.round_number === latest);
  const approved = current.filter((stage) => stage.status === "approve").length;
  return `${approved} of ${current.length} step${current.length === 1 ? "" : "s"} approved${latest > 1 ? ` · round ${latest}` : ""}`;
}

const stageStatuses: Record<string, { label: string; tone: "neutral" | "info" | "success" | "warning" | "danger"; Icon: typeof Circle }> = { waiting: { label: "Upcoming", tone: "neutral", Icon: Circle }, pending: { label: "Pending", tone: "warning", Icon: Clock3 }, approve: { label: "Approved", tone: "success", Icon: CheckCircle2 }, needs_correction: { label: "Correction requested", tone: "warning", Icon: RotateCcw }, reject: { label: "Rejected", tone: "danger", Icon: XCircle }, cancelled: { label: "Not reached", tone: "neutral", Icon: Circle }, skipped: { label: "Skipped", tone: "neutral", Icon: Circle }, superseded: { label: "Closed by another approver", tone: "neutral", Icon: Circle }, reassigned: { label: "Reassigned", tone: "neutral", Icon: RotateCcw } };
function StageStatusPill({ status }: { status: string }) { const entry = stageStatuses[status] ?? { label: status, tone: "neutral" as const, Icon: Circle }; return <StatusPill tone={entry.tone} icon={<entry.Icon size={14} aria-hidden="true" />}>{entry.label}</StatusPill>; }
function formatDate(value: string) { return new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric" }).format(new Date(value)); }
