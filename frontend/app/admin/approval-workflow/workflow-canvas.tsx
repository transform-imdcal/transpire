"use client";

import { AlertTriangle, BellRing, CheckCircle2, Clock, Columns2, GitBranch, GitFork, Lightbulb, Plus, SkipForward, UserRound, UsersRound } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { describeCondition, type ConditionField } from "@/lib/approval-flow";
import { type BuilderStage, type GroupOption, type NewStageKind, type PreviewStep, type SeqPath, type TreeCondition, type TreeNode, conditionProblems, modeLabels, relationshipLabels, sequenceItems, stageProblems, unresolvedLabels } from "./builder-types";
import styles from "./builder.module.css";

export type InsertKind = NewStageKind | "condition";

type CanvasProps = {
  tree: TreeNode[];
  stages: BuilderStage[];
  labels: Map<string, string>;
  groups: GroupOption[];
  selected: string | null;
  /** Test results by step uid. */
  preview: Map<string, PreviewStep> | null;
  readOnly: boolean;
  valueName: (field: ConditionField, value: string) => string;
  onSelect: (uid: string) => void;
  /** Insert into the sequence at `path`, at node position `index`; `parallel` joins the step before it. */
  onInsert: (path: SeqPath, index: number, kind: InsertKind, parallel: boolean) => void;
};

const KINDS: Array<{ source: InsertKind; title: string; detail: string; Icon: typeof GitBranch }> = [
  { source: "dynamic", title: "Dynamic approver", detail: "Reporting manager or HoD, from the HR file", Icon: GitBranch },
  { source: "group", title: "Fixed approver group", detail: "A named group such as Finance Head", Icon: UsersRound },
  { source: "person", title: "Named person", detail: "One specific employee", Icon: UserRound },
  { source: "condition", title: "Condition", detail: "Yes / No branches, e.g. Kaizen or Project", Icon: GitFork },
];
const MAX_DEPTH = 4;

/**
 * The approval route drawn top to bottom: trigger, steps and condition blocks, outcome.
 * Steps side by side run at the same time; a condition sends each idea down Yes or No,
 * and both branches continue with whatever follows the block.
 */
export function WorkflowCanvas(props: CanvasProps) {
  return <div className={styles.canvas} aria-label="Approval route">
    <div className={styles.terminal} data-kind="start">
      <span className={styles.terminalIcon}><Lightbulb size={18} aria-hidden="true" /></span>
      <span><strong>Idea submitted</strong><small>By any Contributor</small></span>
    </div>
    <Sequence {...props} sequence={props.tree} path={[]} depth={0} />
    <div className={styles.terminal} data-kind="end">
      <span className={styles.terminalIcon}><CheckCircle2 size={18} aria-hidden="true" /></span>
      <span><strong>Approved</strong><small>The project charter opens for the submitter</small></span>
    </div>
  </div>;
}

function Sequence(props: CanvasProps & { sequence: TreeNode[]; path: SeqPath; depth: number }) {
  const { sequence, path, depth, stages, readOnly, onInsert } = props;
  const byUid = new Map(stages.map((stage) => [stage.uid, stage]));
  const items = sequenceItems(sequence, byUid);
  // Node index in the sequence just after each item: where a step added below it goes.
  const ends = items.map((_, index) => items.slice(0, index + 1).reduce((total, item) => total + (item.kind === "level" ? item.uids.length : 1), 0));
  const allowCondition = depth < MAX_DEPTH;
  return <div className={styles.sequence}>
    <Connector readOnly={readOnly} allowCondition={allowCondition} label={`Add at the start${path.length ? " of this branch" : ""}`} onPick={(kind) => onInsert(path, 0, kind, false)} />
    {items.map((item, itemIndex) => {
      const after = ends[itemIndex];
      const key = item.kind === "level" ? item.uids[0] : item.node.uid;
      return <div key={key} className={styles.slot}>
        {item.kind === "level"
          ? <Level {...props} uids={item.uids} onAlongside={(kind) => onInsert(path, after, kind, true)} />
          : <ConditionBlock {...props} node={item.node} path={path} depth={depth} />}
        <Connector readOnly={readOnly} allowCondition={allowCondition} label="Add a step here" onPick={(kind) => onInsert(path, after, kind, false)} />
      </div>;
    })}
  </div>;
}

function Level({ uids, stages, labels, groups, selected, preview, readOnly, onSelect, onAlongside }: CanvasProps & { uids: string[]; onAlongside: (kind: InsertKind) => void }) {
  const byUid = new Map(stages.map((stage) => [stage.uid, stage]));
  const parallel = uids.length > 1;
  const first = labels.get(uids[0]) ?? "";
  return <div className={styles.level} data-parallel={parallel} role="group" aria-label={parallel ? `Step ${first.replace(/[A-Z]$/, "")}: ${uids.length} steps at the same time` : `Step ${first}`}>
    {parallel ? <span className={styles.levelTag}><Columns2 size={12} aria-hidden="true" />At the same time · all must approve</span> : null}
    <div className={styles.levelRow}>
      {uids.map((uid) => {
        const stage = byUid.get(uid);
        return stage ? <StepNode key={uid} stage={stage} label={labels.get(uid) ?? ""} groups={groups} selected={selected === uid} preview={preview?.get(uid) ?? null} onSelect={onSelect} /> : null;
      })}
      {readOnly ? null : <AddMenu className={styles.alongside} label="Add a step that runs at the same time" title="Run in parallel" allowCondition={false} onPick={onAlongside}>
        <Plus size={14} aria-hidden="true" /><span>Parallel</span>
      </AddMenu>}
    </div>
  </div>;
}

function ConditionBlock(props: CanvasProps & { node: TreeCondition; path: SeqPath; depth: number }) {
  const { node, path, depth, selected, onSelect, valueName } = props;
  const problems = conditionProblems(node);
  return <div className={styles.condition}>
    <button type="button" className={styles.conditionHead} data-selected={selected === node.uid} data-invalid={problems.length > 0} aria-pressed={selected === node.uid} onClick={() => onSelect(node.uid)}>
      <span className={styles.nodeHead}>
        <span className={styles.conditionIcon}><GitFork size={16} aria-hidden="true" /></span>
        <span className={styles.nodeTitle}><small>Condition</small><strong>{node.name.trim() || "Untitled condition"}</strong></span>
      </span>
      <span className={styles.conditionRule}>{describeCondition({ type: "condition", key: node.key, name: node.name, match: node.match, rules: node.rules, yes: [], no: [] }, valueName)}</span>
      {problems.length ? <span className={styles.problem}><AlertTriangle size={13} aria-hidden="true" />{problems[0]}</span> : null}
    </button>
    <div className={styles.branches}>
      {(["yes", "no"] as const).map((branch) => <div key={branch} className={styles.branch} data-branch={branch}>
        <span className={styles.branchTag}>{branch === "yes" ? "Yes" : "No"}</span>
        {node[branch].length ? null : <span className={styles.branchEmpty}>{branch === "yes" ? "No extra steps" : "No extra steps: continues below"}</span>}
        <Sequence {...props} sequence={node[branch]} path={[...path, node.uid, branch]} depth={depth + 1} />
      </div>)}
    </div>
  </div>;
}

function Connector({ readOnly, allowCondition, label, onPick }: { readOnly: boolean; allowCondition: boolean; label: string; onPick: (kind: InsertKind) => void }) {
  return <div className={styles.connector}>
    <span className={styles.line} aria-hidden="true" />
    {readOnly ? null : <AddMenu className={styles.addButton} label={label} allowCondition={allowCondition} onPick={onPick}>
      <Plus size={14} aria-hidden="true" />
    </AddMenu>}
  </div>;
}

function AddMenu({ className, label, title, allowCondition, onPick, children }: { className: string; label: string; title?: string; allowCondition: boolean; onPick: (kind: InsertKind) => void; children: React.ReactNode }) {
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
      {KINDS.filter((kind) => allowCondition || kind.source !== "condition").map(({ source, title: kindTitle, detail, Icon }) => <button key={source} type="button" role="menuitem" onClick={() => { onPick(source); setOpen(false); }}>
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
  return <button type="button" className={styles.node} data-kind={kind} data-selected={selected} data-invalid={problems.length > 0} data-off-route={preview?.outcome === "not_on_route"} onClick={() => onSelect(stage.uid)} aria-pressed={selected}>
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
        : <><strong>{preview.outcome === "skipped" ? "Skipped" : "Not on this route"}</strong><small>{preview.note}</small></>}
    </span> : null}
  </button>;
}
