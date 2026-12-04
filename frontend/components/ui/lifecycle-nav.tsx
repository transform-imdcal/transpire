import { Check, ClipboardCheck, FilePenLine, FolderKanban, Lightbulb, LockKeyhole } from "lucide-react";
import type { ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import styles from "./lifecycle-nav.module.css";

export type LifecycleStep = "idea" | "approval" | "charter" | "project";
const ORDER: LifecycleStep[] = ["idea", "approval", "charter", "project"];

/** Where an idea has reached, from its status: draft → approval → charter → delivery. */
export function lifecycleStage(status: string): LifecycleStep {
  if (status === "draft") return "idea";
  if (["approved", "charter_in_progress"].includes(status)) return "charter";
  if (status === "charter_submitted") return "project";
  return "approval";
}

/**
 * One bar that ties an idea's pages together: the idea, its approval route, its charter, and its project.
 * Reached steps are links; the page you're on is highlighted; steps not reached yet say when they open.
 */
export function LifecycleNav({ ideaId, reference, projectId, stage, current, rejected = false }: {
  ideaId: string; reference: string; projectId: string | null; stage: LifecycleStep; current: LifecycleStep; rejected?: boolean;
}) {
  const reached = ORDER.indexOf(stage);
  const steps: Array<{ key: LifecycleStep; label: string; icon: ReactNode; href: string | null; waiting: string }> = [
    { key: "idea", label: reference, icon: <Lightbulb size={15} />, href: `/ideas/${ideaId}`, waiting: "" },
    { key: "approval", label: "Approval", icon: <ClipboardCheck size={15} />, href: `/ideas/${ideaId}#approval`, waiting: "After submission" },
    { key: "charter", label: "Charter", icon: <FilePenLine size={15} />, href: projectId ? `/projects/${projectId}/charter` : null, waiting: "Opens when approved" },
    { key: "project", label: "Project", icon: <FolderKanban size={15} />, href: projectId && stage === "project" ? `/projects/${projectId}` : null, waiting: "Starts when the charter is submitted" },
  ];
  return <nav className={styles.nav} aria-label="Idea to project">
    <ol>
      {steps.map((step, index) => {
        const state = step.key === current ? "current" : index < reached ? "done" : index === reached ? (rejected ? "stopped" : "active") : "upcoming";
        const open = index <= reached && step.href;
        const content = <><span className={styles.icon} aria-hidden="true">{state === "done" ? <Check size={14} /> : index > reached ? <LockKeyhole size={13} /> : step.icon}</span><span className={styles.text}><strong>{step.label}</strong>{index > reached ? <small>{step.waiting}</small> : null}</span></>;
        return <li key={step.key} data-state={state} data-stage={step.key}>
          {open && step.key !== current ? <Link href={step.href as string}>{content}</Link> : <span aria-current={step.key === current ? "page" : undefined}>{content}</span>}
        </li>;
      })}
    </ol>
  </nav>;
}
