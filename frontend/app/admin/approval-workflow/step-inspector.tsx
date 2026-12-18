"use client";

import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronDown, GitBranch, Search, Trash2, UserRound, UsersRound, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { SelectField } from "@/components/ui/select-field";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { apiRequest } from "@/lib/api";
import { type Assignee, type BuilderStage, type GroupOption, type NotifyKind, type Relationship, type StageMode, type StageSource, type UnresolvedRule, modeLabels, notifyLabels, relationshipLabels, stageProblems, unresolvedLabels } from "./builder-types";
import styles from "./builder.module.css";

export type StepPlacement = {
  label: string;
  /** Steps in this step's level, including it; above 1 means it runs in parallel. */
  levelSize: number;
  /** Can be moved earlier / later (within its parallel row, or as a whole step). */
  canMoveBack: boolean;
  canMoveForward: boolean;
  /** Can join the step before it (not the first step). */
  canRunInParallel: boolean;
  count: number;
};

type InspectorProps = {
  stage: BuilderStage;
  placement: StepPlacement;
  groups: GroupOption[];
  /** Departments a Department head step can name. */
  departments: { value: string; label: string }[];
  readOnly: boolean;
  onChange: (stage: BuilderStage) => void;
  onMove: (direction: -1 | 1) => void;
  onToggleParallel: (parallel: boolean) => void;
  onRemove: () => void;
  onClose?: () => void;
};

/** A collapsible group of settings; closed, it shows what is set in one line. */
export function InspectorSection({ title, summary, defaultOpen = false, children }: { title: string; summary?: ReactNode; defaultOpen?: boolean; children: ReactNode }) {
  return <details className={styles.section} open={defaultOpen}>
    <summary><span><strong>{title}</strong>{summary ? <small>{summary}</small> : null}</span><ChevronDown size={16} aria-hidden="true" /></summary>
    <div className={styles.sectionBody}>{children}</div>
  </details>;
}

export function CloseButton({ onClose }: { onClose?: () => void }) {
  return onClose ? <button type="button" onClick={onClose} aria-label="Close settings" title="Close (Esc)"><X size={16} aria-hidden="true" /></button> : null;
}

/** The few settings a step can have. Deliberately small: type, who, mode, timing, fallback. */
export function StepInspector({ stage, placement, groups, departments, readOnly, onChange, onMove, onToggleParallel, onRemove, onClose }: InspectorProps) {
  const { label, levelSize, canMoveBack, canMoveForward, canRunInParallel, count } = placement;
  const inRow = levelSize > 1;
  const set = (patch: Partial<BuilderStage>) => onChange({ ...stage, ...patch });
  const activeGroups = groups.filter((group) => group.is_active);
  const approvalGroups = activeGroups.filter((group) => group.purpose === "approval");
  const describe = (group: GroupOption) => group.members.map((member) => member.display_name).join(", ") || "No members";
  const groupOptions = [{ value: "", label: "Choose a group", description: "Approval groups only" }, ...approvalGroups.map((group) => ({ value: group.id, label: group.name, description: describe(group) }))];
  const notifyGroupOptions = [{ value: "", label: "Choose a group", description: "Any active user group" }, ...activeGroups.map((group) => ({ value: group.id, label: group.name, description: `${group.purpose === "approval" ? "Approval" : "Notification"} · ${describe(group)}` }))];
  const problems = stageProblems(stage);
  const approverSummary = stage.source === "dynamic"
    ? relationshipLabels[stage.relationship ?? "reporting_manager"].title
    : stage.source === "group"
      ? `${approvalGroups.find((group) => group.id === stage.group_id)?.name ?? "No group chosen"} · ${modeLabels[stage.mode].title.toLowerCase()}`
      : stage.assignee_name ?? "No person chosen";
  const switchSource = (source: StageSource) => {
    if (source === stage.source) return;
    set(source === "dynamic"
      ? { source, relationship: "reporting_manager", group_id: null, assignee_membership_id: null, assignee_name: null, mode: "any", name: stage.name || "Reporting manager" }
      : source === "group"
        ? { source, relationship: null, assignee_membership_id: null, assignee_name: null }
        : { source, relationship: null, group_id: null, mode: "any" });
  };

  return <div className={styles.inspector} aria-label={`Settings for step ${label}`}>
    <header className={styles.inspectorHead}>
      <div><small>Step {label}{inRow ? ` · runs with ${levelSize - 1} other${levelSize > 2 ? "s" : ""}` : ""}</small><h2>{stage.name.trim() || "Untitled step"}</h2></div>
      {readOnly ? null : <div className={styles.inspectorTools}>
        <button type="button" onClick={() => onMove(-1)} disabled={!canMoveBack} aria-label={inRow ? "Move step left" : "Move step up"} title={inRow ? "Move left in the parallel row" : "Move up"}>{inRow ? <ArrowLeft size={15} aria-hidden="true" /> : <ArrowUp size={15} aria-hidden="true" />}</button>
        <button type="button" onClick={() => onMove(1)} disabled={!canMoveForward} aria-label={inRow ? "Move step right" : "Move step down"} title={inRow ? "Move right in the parallel row" : "Move down"}>{inRow ? <ArrowRight size={15} aria-hidden="true" /> : <ArrowDown size={15} aria-hidden="true" />}</button>
        <button type="button" data-tone="danger" onClick={onRemove} disabled={count === 1} aria-label="Remove step"><Trash2 size={15} aria-hidden="true" /></button>
        <CloseButton onClose={onClose} />
      </div>}
      {readOnly && onClose ? <div className={styles.inspectorTools}><CloseButton onClose={onClose} /></div> : null}
    </header>
    <fieldset className={styles.inspectorBody} disabled={readOnly}>
      <InspectorSection title="Approver" summary={approverSummary} defaultOpen>
      <div className={styles.setting}>
        <label htmlFor="step-name">Step name</label>
        <input id="step-name" value={stage.name} maxLength={160} onChange={(event) => set({ name: event.target.value })} placeholder="Finance Head approval" />
      </div>

      <div className={styles.setting}>
        <span className={styles.settingLabel}>Approver type</span>
        <div className={styles.segmented} role="radiogroup" aria-label="Approver type">
          <button type="button" role="radio" aria-checked={stage.source === "dynamic"} onClick={() => switchSource("dynamic")}><GitBranch size={15} aria-hidden="true" />Dynamic</button>
          <button type="button" role="radio" aria-checked={stage.source === "group"} onClick={() => switchSource("group")}><UsersRound size={15} aria-hidden="true" />Group</button>
          <button type="button" role="radio" aria-checked={stage.source === "person"} onClick={() => switchSource("person")}><UserRound size={15} aria-hidden="true" />Person</button>
        </div>
      </div>

      {stage.source === "person" ? <PersonPicker stage={stage} disabled={readOnly} onPick={(person) => set(person
        ? { assignee_membership_id: person.membership_id, assignee_name: person.display_name, name: stage.name || `${person.display_name} approval` }
        : { assignee_membership_id: null, assignee_name: null })} /> : null}

      {stage.source === "dynamic" ? <div className={styles.setting}>
        <span className={styles.settingLabel}>Approver, worked out for each submitter</span>
        <div className={styles.choiceList} role="radiogroup" aria-label="Dynamic approver">
          {(Object.keys(relationshipLabels) as Relationship[]).map((key) => <label key={key} className={styles.choice} data-checked={stage.relationship === key}>
            <input type="radio" name="relationship" checked={stage.relationship === key} onChange={() => set({ relationship: key, name: !stage.name || Object.values(relationshipLabels).some((label) => label.title === stage.name) ? relationshipLabels[key].title : stage.name })} />
            <span><strong>{relationshipLabels[key].title}</strong><small>{relationshipLabels[key].detail}</small></span>
          </label>)}
        </div>
        {stage.relationship === "department_head" ? <>
          <SelectField id="step-department" name="department_id" label="Head of which department" value={stage.department_id ?? ""} options={[{ value: "", label: "The submitter's department", description: "Each idea goes to the head of its submitter's department" }, ...departments.map((department) => ({ value: department.value, label: department.label, description: "Always this department, e.g. Finance" }))]} onChange={(value) => set({ department_id: value || null })} />
          <p className={styles.hint}>The rule for the submitter&apos;s site is used first, then their country&apos;s, then the group&apos;s. <Link href="/admin/department-heads">Manage department heads</Link></p>
        </> : null}
      </div> : null}

      {stage.source === "group" ? <>
        <div className={styles.setting}>
          <SelectField id="step-group" name="group_id" label="Approval group" value={stage.group_id ?? ""} options={groupOptions} onChange={(value) => { const chosen = approvalGroups.find((group) => group.id === value); set({ group_id: value || null, name: stage.name || chosen?.name || "" }); }} />
          <p className={styles.hint}><Link href="/admin/user-groups">Manage user groups</Link></p>
        </div>
        <div className={styles.setting}>
          <span className={styles.settingLabel}>When the group has several people</span>
          <div className={styles.choiceList} role="radiogroup" aria-label="Multi-person mode">
            {(Object.keys(modeLabels) as StageMode[]).map((key) => <label key={key} className={styles.choice} data-checked={stage.mode === key}>
              <input type="radio" name="mode" checked={stage.mode === key} onChange={() => set({ mode: key })} />
              <ModeGlyph mode={key} />
              <span><strong>{modeLabels[key].title}</strong><small>{modeLabels[key].detail}</small></span>
            </label>)}
          </div>
        </div>
      </> : null}
      </InspectorSection>

      <InspectorSection title="Timing and fallback" summary={`${stage.sla_hours}h to respond${stage.source === "dynamic" ? "" : ` · if none: ${unresolvedLabels[stage.on_unresolved].toLowerCase()}`}`}>
      <div className={styles.setting}>
        <label htmlFor="step-sla">Response time (hours)</label>
        <input id="step-sla" type="number" min={1} max={8760} value={stage.sla_hours} onChange={(event) => set({ sla_hours: Number(event.target.value) })} />
      </div>

      {stage.source === "dynamic" ? <p className={styles.hint}>{stage.relationship === "department_head" ? "Skipped when no department head rule covers the submitter, or the submitter is the head." : `Skipped when the submitter has no ${stage.relationship === "hod" ? "functional head" : "reporting manager"} in the HR sources, or is that person.`}</p> : <div className={styles.setting}>
        <SelectField id="step-unresolved" name="on_unresolved" label="If no approver is found" value={stage.on_unresolved} onChange={(value) => set({ on_unresolved: value as UnresolvedRule })} options={(Object.keys(unresolvedLabels) as UnresolvedRule[]).map((key) => ({ value: key, label: unresolvedLabels[key], description: key === "skip" ? "Go straight to the next step" : key === "fallback_group" ? "Any one person in that group decides" : "The first available Workspace Admin" }))} />
        {stage.on_unresolved === "fallback_group" ? <SelectField id="step-fallback" name="fallback_group_id" label="Fallback group" value={stage.fallback_group_id ?? ""} options={groupOptions} onChange={(value) => set({ fallback_group_id: value || null })} /> : null}
        <p className={styles.hint}>For example: the submitter is the head of department, someone left, or the group is empty. Submitters never approve their own ideas.</p>
      </div>}
      </InspectorSection>

      <InspectorSection title="Comments" summary={notifyLabels[stage.notify_kind].title}>
      <div className={styles.setting}>
        <SelectField id="step-notify" name="notify_kind" label="Also notify for comments" value={stage.notify_kind} onChange={(value) => set({ notify_kind: value as NotifyKind, notify_group_id: value === "group" ? stage.notify_group_id : null })} options={(Object.keys(notifyLabels) as NotifyKind[]).map((key) => ({ value: key, label: notifyLabels[key].title, description: notifyLabels[key].detail }))} />
        {stage.notify_kind === "group" ? <SelectField id="step-notify-group" name="notify_group_id" label="Group to notify" value={stage.notify_group_id ?? ""} options={notifyGroupOptions} onChange={(value) => set({ notify_group_id: value || null })} /> : null}
        {stage.notify_kind !== "none" ? <p className={styles.hint}>When this step starts they get the idea by email and can comment. Comments don&apos;t block the decision, but the approver confirms before deciding if any are unanswered.</p> : null}
      </div>
      </InspectorSection>

      <InspectorSection title="Placement" summary={[inRow ? "Runs in parallel" : "Runs on its own", stage.skip_if_same_as_previous ? "skips repeats" : null].filter(Boolean).join(" · ")}>
      {canRunInParallel || inRow ? <label className={styles.toggle}>
        <input type="checkbox" checked={inRow} onChange={(event) => onToggleParallel(event.target.checked)} />
        <span><strong>Run at the same time as the step before</strong><small>{inRow ? "Unticking moves this step into its own row, after the others." : "Both are asked together; the route moves on once every step in the row has approved."}</small></span>
      </label> : null}

      <label className={styles.toggle}>
        <input type="checkbox" checked={stage.skip_if_same_as_previous} onChange={(event) => set({ skip_if_same_as_previous: event.target.checked })} />
        <span><strong>Skip if it is the same approver as the step before</strong><small>Avoids asking the same person twice, e.g. when the reporting manager is also the HoD.</small></span>
      </label>
      </InspectorSection>
    </fieldset>
    {problems.length ? <ul className={styles.problems}>{problems.map((problem) => <li key={problem}>{problem}</li>)}</ul> : null}
  </div>;
}

/** Search workspace members and invitees by name or email. */
function PersonPicker({ stage, disabled, onPick }: { stage: BuilderStage; disabled: boolean; onPick: (person: Assignee | null) => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Assignee[]>([]);
  const [state, setState] = useState<"idle" | "searching" | "done" | "error">("idle");

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) return;
    const timer = window.setTimeout(async () => {
      setState("searching");
      try {
        const response = await apiRequest(`/admin/configuration/workflows/assignees?query=${encodeURIComponent(term)}`);
        if (!response.ok) { setState("error"); return; }
        setResults((await response.json() as Assignee[]).slice(0, 8));
        setState("done");
      } catch { setState("error"); }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query]);

  const short = query.trim().length < 2;
  return <div className={styles.setting}>
    <span className={styles.settingLabel}>Approver</span>
    {stage.assignee_membership_id ? <div className={styles.chosen}>
      <span><strong>{stage.assignee_name ?? "Chosen person"}</strong><small>Approves this step whatever the submitter&apos;s department</small></span>
      {disabled ? null : <button type="button" className={styles.linkButton} onClick={() => onPick(null)} aria-label="Change person">Change</button>}
    </div> : <div className={styles.personPick}>
      <div className={styles.searchBox}>
        <Search size={15} aria-hidden="true" />
        <input aria-label="Search people" value={query} placeholder="Name or email" autoComplete="off" disabled={disabled} onChange={(event) => setQuery(event.target.value)} />
        {query ? <button type="button" aria-label="Clear search" onClick={() => setQuery("")}><X size={14} aria-hidden="true" /></button> : null}
      </div>
      {!short && results.length && state !== "error" ? <ul className={styles.results} role="listbox" aria-label="Matching people">{results.map((person) => <li key={person.membership_id}><button type="button" role="option" aria-selected={false} onClick={() => { onPick(person); setQuery(""); setResults([]); }}>
        <strong>{person.display_name}</strong><small>{person.email}{person.status === "pending" ? " · Invited, not signed in yet" : ""}</small>
      </button></li>)}</ul> : null}
    </div>}
    {stage.assignee_membership_id ? null : <p className={styles.hint} aria-live="polite">{state === "error" ? "People search is unavailable. Check the connection, then try again." : !short && state === "done" && !results.length ? "No one found. Only workspace members and invited people can approve; invite them from the HR directory first." : "Workspace members and invited people."}</p>}
  </div>;
}

/** A tiny picture of how approvers are arranged in each mode. */
function ModeGlyph({ mode }: { mode: StageMode }) {
  const dots = mode === "round_robin" ? 1 : 3;
  return <svg className={styles.glyph} viewBox="0 0 40 24" aria-hidden="true">
    {mode === "all_sequential"
      ? <>{[6, 20, 34].map((x) => <circle key={x} cx={x} cy={12} r={4} />)}<path d="M10 12h6M24 12h6" /></>
      : mode === "round_robin"
        ? <><circle cx={20} cy={12} r={4} /><path d="M9 7a12 12 0 0 1 22 0M31 17a12 12 0 0 1-22 0" fill="none" /></>
        : <>{[5, 12, 19].slice(0, dots).map((y) => <circle key={y} cx={mode === "any" && y !== 12 ? 26 : 26} cy={y} r={3.5} data-dim={mode === "any" && y !== 12} />)}<path d="M4 12h8M12 12L22 5M12 12h10M12 12l10 7" fill="none" /></>}
  </svg>;
}
