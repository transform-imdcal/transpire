"use client";

import { AlertTriangle, BellRing, CheckCircle2, Clock, Columns2, GitBranch, Lightbulb, Plus, SkipForward, UserRound, UsersRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { type BuilderStage, type GroupOption, type NewStageKind, type PreviewStep, modeLabels, relationshipLabels, stageProblems, stepLabels, toLevels, unresolvedLabels } from "./builder-types";
import styles from "./builder.module.css";

type CanvasProps = {
  stages: BuilderStage[];
  groups: GroupOption[];
  selected: string | null;
  preview: PreviewStep[] | null;
  readOnly: boolean;
  onSelect: (uid: string) => void;
  /** Insert at a flat index; `parallel` joins the level of the step before it. */
  onInsert: (index: number, source: NewStageKind, parallel: boolean) => void;
};

const KINDS: Array<{ source: NewStageKind; title: string; detail: string; Icon: typeof GitBranch }> = [
  { source: "dynamic", title: "Dynamic approver", detail: "Reporting manager or HoD, from the HR file", Icon: GitBranch },
  { source: "group", title: "Fixed approver group", detail: "A named group such as Finance Head", Icon: UsersRound },
  { source: "person", title: "Named person", detail: "One specific employee", Icon: UserRound },
];

/** The approval route drawn top to bottom: trigger, levels of steps, outcome. Steps side by side run at the same time. */
export function WorkflowCanvas({ stages, groups, selected, preview, readOnly, onSelect, onInsert }: CanvasProps) {
  const levels = toLevels(stages);
  const labels = stepLabels(stages);
  const flatIndex = new Map(stages.map((stage, index) => [stage.uid, index]));
  // Flat index just after each level: where a step added below or alongside it goes.
  const ends = levels.map((_, levelIndex) => levels.slice(0, levelIndex + 1).reduce((total, level) => total + level.length, 0));
  return <ol className={styles.canvas} aria-label="Approval route">
    <li className={styles.terminal} data-kind="start">
      <span className={styles.terminalIcon}><Lightbulb size={18} aria-hidden="true" /></span>
      <span><strong>Idea submitted</strong><small>By any Contributor</small></span>
    </li>
    <Connector index={0} readOnly={readOnly} onInsert={onInsert} />
    {levels.map((level, levelIndex) => {
      const after = ends[levelIndex];
      return <li key={level[0].uid} className={styles.slot}>
        <div className={styles.level} data-parallel={level.length > 1} role="group" aria-label={level.length > 1 ? `Step ${levelIndex + 1}: ${level.length} steps at the same time` : `Step ${levelIndex + 1}`}>
          {level.length > 1 ? <span className={styles.levelTag}><Columns2 size={12} aria-hidden="true" />At the same time · all must approve</span> : null}
          <div className={styles.levelRow}>
            {level.map((stage) => {
              const index = flatIndex.get(stage.uid) ?? 0;
              return <StepNode key={stage.uid} stage={stage} label={labels.get(stage.uid) ?? String(index + 1)} groups={groups} selected={selected === stage.uid} preview={preview?.[index] ?? null} onSelect={onSelect} />;
            })}
            {readOnly ? null : <AddMenu className={styles.alongside} label={`Add a step that runs at the same time as step ${levelIndex + 1}`} title="Run in parallel" onPick={(source) => onInsert(after, source, true)}>
              <Plus size={14} aria-hidden="true" /><span>Parallel</span>
            </AddMenu>}
          </div>
        </div>
        <Connector index={after} readOnly={readOnly} onInsert={onInsert} />
      </li>;
    })}
    <li className={styles.terminal} data-kind="end">
      <span className={styles.terminalIcon}><CheckCircle2 size={18} aria-hidden="true" /></span>
      <span><strong>Approved</strong><small>The project charter opens for the submitter</small></span>
    </li>
  </ol>;
}

function Connector({ index, readOnly, onInsert }: { index: number; readOnly: boolean; onInsert: CanvasProps["onInsert"] }) {
  return <div className={styles.connector}>
    <span className={styles.line} aria-hidden="true" />
    {readOnly ? null : <AddMenu className={styles.addButton} label={`Add a step at position ${index + 1}`} onPick={(source) => onInsert(index, source, false)}>
      <Plus size={14} aria-hidden="true" />
    </AddMenu>}
  </div>;
}

function AddMenu({ className, label, title, onPick, children }: { className: string; label: string; title?: string; onPick: (source: NewStageKind) => void; children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", escape); };
  }, [open]);
  return <div className={styles.addAnchor} ref={root}>
    <button type="button" className={className} aria-expanded={open} aria-label={label} title={title ?? label} onClick={() => setOpen((value) => !value)}>{children}</button>
    {open ? <div className={styles.addMenu} role="menu">
      {KINDS.map(({ source, title: kindTitle, detail, Icon }) => <button key={source} type="button" role="menuitem" onClick={() => { onPick(source); setOpen(false); }}>
        <span data-kind={source}><Icon size={16} aria-hidden="true" /></span>
        <span><strong>{kindTitle}</strong><small>{detail}</small></span>
      </button>)}
    </div> : null}
  </div>;
}

function StepNode({ stage, label, groups, selected, preview, onSelect }: { stage: BuilderStage; label: string; groups: GroupOption[]; selected: boolean; preview: PreviewStep | null; onSelect: (uid: string) => void }) {
  const problems = stageProblems(stage);
  const group = groups.find((item) => item.id === stage.group_id);
  const fallback = groups.find((item) => item.id === stage.fallback_group_id);
  const kind = stage.source;
  const Icon = kind === "dynamic" ? GitBranch : kind === "group" ? UsersRound : UserRound;
  const who = stage.source === "dynamic"
    ? stage.relationship ? relationshipLabels[stage.relationship].title : "Not chosen"
    : stage.source === "group" ? group?.name ?? "No group chosen" : stage.assignee_name ?? "No one chosen";
  return <button type="button" className={styles.node} data-kind={kind} data-selected={selected} data-invalid={problems.length > 0} onClick={() => onSelect(stage.uid)} aria-pressed={selected}>
    <span className={styles.nodeHead}>
      <span className={styles.nodeIcon}><Icon size={16} aria-hidden="true" /></span>
      <span className={styles.nodeTitle}><small>Step {label} · {kind === "dynamic" ? "Dynamic" : kind === "group" ? "Fixed group" : "Named person"}</small><strong>{stage.name.trim() || "Untitled step"}</strong></span>
    </span>
    <span className={styles.nodeWho}>{who}{stage.source === "group" && group ? <em>{modeLabels[stage.mode].title}</em> : null}</span>
    <span className={styles.chips}>
      <span><Clock size={12} aria-hidden="true" />{stage.sla_hours}h</span>
      <span title="If no approver is found">If none: {stage.source === "dynamic" ? "skip" : stage.on_unresolved === "fallback_group" ? fallback?.name ?? "group" : unresolvedLabels[stage.on_unresolved].replace("Send to a ", "").replace("Skip this step", "skip")}</span>
      {stage.skip_if_same_as_previous ? <span><SkipForward size={12} aria-hidden="true" />Skips repeats</span> : null}
      {stage.notify_kind !== "none" ? <span data-tone="notify"><BellRing size={12} aria-hidden="true" />Notifies {stage.notify_kind === "group" ? groups.find((item) => item.id === stage.notify_group_id)?.name ?? "a group" : stage.notify_kind === "hods_all" ? "all HoDs" : "HoDs here"}</span> : null}
    </span>
    {problems.length ? <span className={styles.problem}><AlertTriangle size={13} aria-hidden="true" />{problems[0]}</span> : null}
    {preview ? <span className={styles.previewResult} data-outcome={preview.outcome}>
      {preview.outcome === "assigned"
        ? <><strong>{preview.approvers.map((approver) => approver.display_name).join(", ")}</strong><small>{preview.note}</small></>
        : <><strong>Skipped</strong><small>{preview.note}</small></>}
    </span> : null}
  </button>;
}
