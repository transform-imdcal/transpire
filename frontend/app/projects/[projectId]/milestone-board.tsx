"use client";

import { ArrowDown, ArrowUp, CalendarRange, Check, ClipboardList, List, Plus, Trash2, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { Modal } from "@/components/ui/modal";
import { OwnerPicker } from "@/components/ui/owner-picker";
import { PersonLink } from "@/components/ui/person-link";
import { apiRequest } from "@/lib/api";
import styles from "./milestone-board.module.css";

type Task = { id: string; title: string; owner_name: string; owner_user_id: string | null; due_date: string | null; status: string };
export type BoardMilestone = {
  id: string; position: number; title: string; owner_name: string; owner_user_id: string | null; owner_user_ids?: string[];
  planned_start: string | null; planned_end: string | null; actual_start: string | null; actual_end: string | null;
  weight: string; progress: string; status: string; completion_criteria: string; evidence: string; actions: Task[];
  baseline_planned_end?: string | null; baseline_weight?: string | null; variance_days?: number | null;
};
type Person = { user_id: string; display_name: string };
export type BoardProject = {
  id: string; progress: string; start_date: string | null; target_completion_date: string | null; baseline_version: number;
  milestones: BoardMilestone[]; can_manage_plan: boolean; owner_candidates: Person[];
};
type Toast = { text: string; undo?: () => Promise<void> };
type SaveState = "idle" | "saving" | "saved" | "error";

const statuses = [
  { value: "not_started", label: "Not started" }, { value: "in_progress", label: "In progress" },
  { value: "blocked", label: "Blocked" }, { value: "complete", label: "Complete" },
];

/** Milestones as a table with planned and actual dates. A row opens a pop-up where every change saves itself. */
export function MilestoneBoard<P extends BoardProject>({ project, onChange }: { project: P; onChange: (project: P) => void }) {
  const [view, setView] = useState<"list" | "timeline">("list");
  const [openId, setOpenId] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [toast, setToast] = useState<Toast | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const editable = project.can_manage_plan;
  const open = project.milestones.find((milestone) => milestone.id === openId) ?? null;

  useEffect(() => { if (!toast) return; const timer = window.setTimeout(() => setToast(null), 6000); return () => window.clearTimeout(timer); }, [toast]);

  /** Send one change; on success the whole project comes back so totals stay right. */
  const send = useCallback(async (method: string, path: string, body?: unknown): Promise<boolean> => {
    setBusy(true); setError(""); setSaveState("saving");
    try {
      const response = await apiRequest(`/projects/${project.id}${path}`, { method, body: body === undefined ? undefined : JSON.stringify(body) });
      const payload = await response.json().catch(() => null) as P | { detail?: unknown } | null;
      if (!response.ok) throw new Error(typeof (payload as { detail?: unknown } | null)?.detail === "string" ? (payload as { detail: string }).detail : "That change didn't save. Try again.");
      onChange(payload as P);
      setSaveState("saved");
      return true;
    } catch (caught) { setError(caught instanceof Error ? caught.message : "That change didn't save. Try again."); setSaveState("error"); return false; }
    finally { setBusy(false); }
  }, [onChange, project.id]);

  const patch = useCallback((milestone: BoardMilestone, changes: Record<string, unknown>, label?: string) => {
    const before = Object.fromEntries(Object.keys(changes).filter((key) => key !== "reason").map((key) => [key, (milestone as unknown as Record<string, unknown>)[key]]));
    // Status changes also fill dates; Undo puts those back too.
    if ("status" in changes) Object.assign(before, { status: milestone.status, actual_start: milestone.actual_start, actual_end: milestone.actual_end });
    return send("PATCH", `/milestones/${milestone.id}`, changes).then((ok) => {
      if (ok && label) setToast({ text: label, undo: async () => { await send("PATCH", `/milestones/${milestone.id}`, before); setToast({ text: "Change undone" }); } });
      return ok;
    });
  }, [send]);

  const setStatus = (milestone: BoardMilestone, status: string, quiet = false) => {
    if (status === milestone.status) return;
    void patch(milestone, { status }, quiet ? undefined : `"${milestone.title}" is now ${statuses.find((item) => item.value === status)?.label.toLowerCase()}`);
  };

  const completeCount = project.milestones.filter((milestone) => milestone.status === "complete").length;

  return <section className={styles.board} aria-labelledby="milestones-heading">
    <header className={styles.head}>
      <div><h2 id="milestones-heading">Milestones</h2><p>{project.milestones.length ? `${completeCount} of ${project.milestones.length} complete` : "No milestones yet"}</p></div>
      <div className={styles.headActions}>
        <div className={styles.toggle} role="group" aria-label="View">
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}><List size={15} aria-hidden="true" />Table</button>
          <button type="button" aria-pressed={view === "timeline"} onClick={() => setView("timeline")}><CalendarRange size={15} aria-hidden="true" />Timeline</button>
        </div>
        {editable ? <button type="button" className={styles.primary} onClick={() => setAdding(true)}><Plus size={16} aria-hidden="true" />Add milestone</button> : null}
      </div>
    </header>

    {error && !open ? <p className={styles.error} role="alert">{error}<button type="button" aria-label="Dismiss" onClick={() => setError("")}><X size={14} /></button></p> : null}

    {!project.milestones.length ? <div className={styles.empty}><ClipboardList size={22} aria-hidden="true" /><p>{editable ? "Add the first milestone to start tracking delivery." : "The project lead hasn't added milestones yet."}</p></div>
      : view === "list" ? <MilestoneTable milestones={project.milestones} editable={editable} busy={busy} onOpen={setOpenId} onStatus={setStatus} />
      : <Timeline project={project} onOpen={setOpenId} />}

    {open ? <MilestoneModal key={open.id} milestone={open} project={project} editable={editable} busy={busy} saveState={saveState} error={error} onClose={() => { setOpenId(null); setError(""); setSaveState("idle"); }} onPatch={patch} onSend={send} onStatus={(status) => setStatus(open, status, true)} /> : null}
    {adding ? <AddMilestoneModal project={project} busy={busy} onClose={() => setAdding(false)} onAdd={async (body) => { if (await send("POST", "/milestones", body)) { setAdding(false); setToast({ text: `Added "${body.title}"` }); } }} /> : null}

    <div className={styles.toastSlot} aria-live="polite">{toast ? <div className={styles.toast}><Check size={16} aria-hidden="true" /><span>{toast.text}</span>{toast.undo ? <button type="button" onClick={() => { const undo = toast.undo; setToast(null); void undo?.(); }}><Undo2 size={14} aria-hidden="true" />Undo</button> : null}</div> : null}</div>
  </section>;
}

function MilestoneTable({ milestones, editable, busy, onOpen, onStatus }: { milestones: BoardMilestone[]; editable: boolean; busy: boolean; onOpen: (id: string) => void; onStatus: (milestone: BoardMilestone, status: string) => void }) {
  return <div className={styles.tableWrap}>
    <table className={styles.table}>
      <thead><tr>
        <th scope="col">#</th><th scope="col">Milestone</th>
        <th scope="col">Planned start</th><th scope="col">Planned end</th>
        <th scope="col">Actual start</th><th scope="col">Actual end</th>
        <th scope="col">Status</th>
      </tr></thead>
      <tbody>{milestones.map((milestone) => {
        const done = milestone.actions.filter((task) => task.status === "complete").length;
        return <tr key={milestone.id} data-status={milestone.status} onClick={() => onOpen(milestone.id)}>
          <td className={styles.num}><span className={styles.position}>{milestone.status === "complete" ? <Check size={13} aria-hidden="true" /> : milestone.position}</span></td>
          <th scope="row">
            <button type="button" className={styles.rowLink} onClick={(event) => { event.stopPropagation(); onOpen(milestone.id); }}>{milestone.title}</button>
            <small>{[milestone.owner_name || "Unassigned", milestone.actions.length ? `${done} of ${milestone.actions.length} tasks` : null].filter(Boolean).join(" · ")}</small>
          </th>
          <td data-label="Planned start">{formatShort(milestone.planned_start)}</td>
          <td data-label="Planned end">{formatShort(milestone.planned_end)}<Variance days={milestone.variance_days} /></td>
          <td data-label="Actual start">{formatShort(milestone.actual_start)}</td>
          <td data-label="Actual end">{formatShort(milestone.actual_end)}</td>
          <td data-label="Status" onClick={(event) => event.stopPropagation()}>
            {editable ? <StatusSelect value={milestone.status} disabled={busy} label={`Status of ${milestone.title}`} onChange={(status) => onStatus(milestone, status)} /> : <span className={styles.statusPill} data-status={milestone.status}>{statuses.find((item) => item.value === milestone.status)?.label ?? milestone.status}</span>}
          </td>
        </tr>;
      })}</tbody>
    </table>
  </div>;
}

function StatusSelect({ value, label, disabled, onChange }: { value: string; label: string; disabled: boolean; onChange: (value: string) => void }) {
  return <select className={styles.statusSelect} data-status={value} aria-label={label} value={value} disabled={disabled} onChange={(event) => onChange(event.target.value)}>
    {statuses.map((status) => <option key={status.value} value={status.value}>{status.label}</option>)}
  </select>;
}

function Variance({ days }: { days?: number | null }) {
  if (!days) return null;
  return <span className={styles.variance} data-tone={days > 0 ? "warning" : "success"} title="Compared with the submitted charter">{days > 0 ? `+${days} d` : `−${Math.abs(days)} d`}</span>;
}

/** Keeps a field's local value and saves it a moment after typing stops (or straight away). */
function useAutosave<T>(initial: T, save: (value: T) => void, delay = 800) {
  const [value, setValue] = useState(initial);
  const saved = useRef(initial);
  const timer = useRef<number | null>(null);
  const saveRef = useRef(save);
  useEffect(() => { saveRef.current = save; }, [save]);
  const commit = useCallback((next: T) => {
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = null;
    if (next === saved.current) return;
    saved.current = next;
    saveRef.current(next);
  }, []);
  const change = useCallback((next: T, now = false) => {
    setValue(next);
    if (timer.current) window.clearTimeout(timer.current);
    if (now) commit(next);
    else timer.current = window.setTimeout(() => commit(next), delay);
  }, [commit, delay]);
  // Save anything still pending when the pop-up closes.
  const latest = useRef(value);
  useEffect(() => { latest.current = value; }, [value]);
  useEffect(() => () => { if (timer.current) { window.clearTimeout(timer.current); if (latest.current !== saved.current) saveRef.current(latest.current); } }, []);
  return [value, change, () => commit(latest.current)] as const;
}

/* ---------- Pop-up for one milestone: every field saves on its own ---------- */

function MilestoneModal({ milestone, project, editable, busy, saveState, error, onClose, onPatch, onSend, onStatus }: {
  milestone: BoardMilestone; project: BoardProject; editable: boolean; busy: boolean; saveState: SaveState; error: string; onClose: () => void;
  onPatch: (milestone: BoardMilestone, changes: Record<string, unknown>, label?: string) => Promise<boolean>;
  onSend: (method: string, path: string, body?: unknown) => Promise<boolean>; onStatus: (status: string) => void;
}) {
  const baselined = Boolean(milestone.baseline_planned_end);
  const save = useCallback((field: string) => (value: string) => { void onPatch(milestone, { [field]: value === "" && field !== "completion_criteria" && field !== "evidence" ? null : value }); }, [milestone, onPatch]);
  const [plannedStart, setPlannedStart] = useAutosave(milestone.planned_start ?? "", save("planned_start"), 0);
  const [actualStart, setActualStart] = useAutosave(milestone.actual_start ?? "", save("actual_start"), 0);
  const [actualEnd, setActualEnd] = useAutosave(milestone.actual_end ?? "", save("actual_end"), 0);
  const [criteria, setCriteria, flushCriteria] = useAutosave(milestone.completion_criteria, save("completion_criteria"));
  const [evidence, setEvidence, flushEvidence] = useAutosave(milestone.evidence, save("evidence"));

  // Title and planned end are part of the charter baseline: after the charter is submitted a change
  // needs a reason, so they save once one is given.
  const [plan, setPlan] = useState({ title: milestone.title, planned_end: milestone.planned_end ?? "" });
  const [reason, setReason] = useState("");
  const planChanged = plan.title.trim() !== milestone.title || (plan.planned_end || null) !== milestone.planned_end;
  const planReady = planChanged && plan.title.trim() && (!baselined || reason.trim());
  const planTimer = useRef<number | null>(null);
  useEffect(() => {
    if (!planReady || !editable) return;
    planTimer.current = window.setTimeout(() => {
      const changes: Record<string, unknown> = {};
      if (plan.title.trim() !== milestone.title) changes.title = plan.title.trim();
      if ((plan.planned_end || null) !== milestone.planned_end) changes.planned_end = plan.planned_end || null;
      void onPatch(milestone, { ...changes, reason: reason.trim() }).then((ok) => { if (ok) setReason(""); });
    }, 900);
    return () => { if (planTimer.current) window.clearTimeout(planTimer.current); };
  }, [planReady, plan, reason, editable, milestone, onPatch]);

  const [removing, setRemoving] = useState(false);
  const [newTask, setNewTask] = useState("");
  const reasonId = useId();
  const status = saveState === "saving" || busy ? "Saving…" : saveState === "error" ? "Not saved" : planChanged && baselined && !reason.trim() ? "Waiting for a reason" : saveState === "saved" ? "All changes saved" : editable ? "Changes save automatically" : "";

  return <Modal
    title={editable ? <input className={styles.titleInput} value={plan.title} maxLength={200} aria-label="Milestone name" onChange={(event) => setPlan({ ...plan, title: event.target.value })} /> : milestone.title}
    subtitle={baselined ? `In the charter: due ${formatDate(milestone.baseline_planned_end ?? null)}` : "Added after the charter was submitted"}
    status={<span className={styles.saveState} data-state={saveState === "error" ? "error" : undefined}>{status}</span>}
    onClose={() => { flushCriteria(); flushEvidence(); onClose(); }}
    footer={editable ? <>
      <div className={styles.arrange}>
        <button type="button" className={styles.secondary} disabled={busy || milestone.position === 1} onClick={() => void onSend("POST", `/milestones/${milestone.id}/move`, { direction: "up" })}><ArrowUp size={15} aria-hidden="true" />Move up</button>
        <button type="button" className={styles.secondary} disabled={busy || milestone.position === project.milestones.length} onClick={() => void onSend("POST", `/milestones/${milestone.id}/move`, { direction: "down" })}><ArrowDown size={15} aria-hidden="true" />Move down</button>
      </div>
      <button type="button" className={styles.danger} disabled={busy} onClick={() => setRemoving(true)}><Trash2 size={15} aria-hidden="true" />Remove</button>
    </> : undefined}
  >
    <div className={styles.panel}>
      {error ? <p className={styles.error} role="alert">{error}</p> : null}
      {removing ? <RemoveConfirm baselined={baselined} busy={busy} onCancel={() => setRemoving(false)} onConfirm={async (why) => { if (await onSend("DELETE", `/milestones/${milestone.id}?reason=${encodeURIComponent(why)}`)) onClose(); }} /> : null}

      <div className={styles.two}>
        <label className={styles.field}><span>Status</span>{editable ? <StatusSelect value={milestone.status} disabled={busy} label="Status" onChange={onStatus} /> : <span className={styles.statusPill} data-status={milestone.status}>{statuses.find((item) => item.value === milestone.status)?.label}</span>}</label>
        <div className={styles.field}><span>Owners</span>
          <OwnerPicker label="Milestone owners" people={project.owner_candidates} value={milestone.owner_user_ids?.length ? milestone.owner_user_ids : milestone.owner_user_id ? [milestone.owner_user_id] : []} disabled={!editable || busy} onChange={(ids) => void onPatch(milestone, { owner_user_ids: ids })} />
        </div>
      </div>

      <fieldset className={styles.dates}>
        <legend>Dates</legend>
        <label className={styles.field}><span>Planned start</span><input type="date" value={plannedStart} max={plan.planned_end || undefined} disabled={!editable} onChange={(event) => setPlannedStart(event.target.value, true)} /></label>
        <label className={styles.field}><span>Planned end</span><input type="date" value={plan.planned_end} min={plannedStart || undefined} disabled={!editable} onChange={(event) => setPlan({ ...plan, planned_end: event.target.value })} /></label>
        <label className={styles.field}><span>Actual start</span><input type="date" value={actualStart} max={actualEnd || undefined} disabled={!editable} onChange={(event) => setActualStart(event.target.value, true)} /></label>
        <label className={styles.field}><span>Actual end</span><input type="date" value={actualEnd} min={actualStart || undefined} disabled={!editable} onChange={(event) => setActualEnd(event.target.value, true)} /></label>
      </fieldset>

      {planChanged && baselined && editable ? <label className={styles.field} htmlFor={reasonId}><span>Why did the plan change?</span><textarea id={reasonId} rows={2} maxLength={500} value={reason} placeholder="Supplier delivery moved by two weeks." onChange={(event) => setReason(event.target.value)} /><small className={styles.muted}>This milestone is in the submitted charter, so the change saves once you give a reason.</small></label> : null}

      <label className={styles.field}><span>Done when</span><textarea rows={2} value={criteria} disabled={!editable} maxLength={2000} placeholder="Pre-heater runs at target temperature for two weeks." onChange={(event) => setCriteria(event.target.value)} onBlur={flushCriteria} /></label>
      <label className={styles.field}><span>Evidence</span><textarea rows={2} value={evidence} disabled={!editable} maxLength={4000} placeholder="Trial log, photos, or a document reference." onChange={(event) => setEvidence(event.target.value)} onBlur={flushEvidence} /></label>

      <section className={styles.panelSection}>
        <header><h3>Tasks</h3>{milestone.actions.length ? <span>{milestone.actions.filter((task) => task.status === "complete").length} of {milestone.actions.length} done</span> : null}</header>
        <ul className={styles.tasks}>
          {milestone.actions.map((task) => <li key={task.id} data-done={task.status === "complete"}>
            <label><input type="checkbox" checked={task.status === "complete"} disabled={!editable || busy} onChange={(event) => void onSend("PATCH", `/milestones/${milestone.id}/tasks/${task.id}`, { status: event.target.checked ? "complete" : "not_started" })} /><span>{task.title}</span></label>
            {task.owner_name || task.due_date ? <small>{task.owner_name ? <PersonLink userId={task.owner_user_id}>{task.owner_name}</PersonLink> : null}{task.owner_name && task.due_date ? " · " : null}{task.due_date ? `due ${formatDate(task.due_date)}` : null}</small> : null}
            {editable ? <button type="button" aria-label={`Delete task ${task.title}`} disabled={busy} onClick={() => void onSend("DELETE", `/milestones/${milestone.id}/tasks/${task.id}`)}><X size={14} /></button> : null}
          </li>)}
        </ul>
        {editable ? <form className={styles.addTask} onSubmit={(event) => { event.preventDefault(); if (!newTask.trim()) return; void onSend("POST", `/milestones/${milestone.id}/tasks`, { title: newTask.trim() }).then((ok) => { if (ok) setNewTask(""); }); }}>
          <input value={newTask} maxLength={500} placeholder="Add a task and press Enter" aria-label="New task" onChange={(event) => setNewTask(event.target.value)} />
          <button type="submit" disabled={busy || !newTask.trim()}><Plus size={15} aria-hidden="true" />Add</button>
        </form> : milestone.actions.length ? null : <p className={styles.muted}>No tasks yet.</p>}
      </section>
    </div>
  </Modal>;
}

function RemoveConfirm({ baselined, busy, onCancel, onConfirm }: { baselined: boolean; busy: boolean; onCancel: () => void; onConfirm: (reason: string) => void }) {
  const [why, setWhy] = useState("");
  return <div className={styles.reason}>
    <p>{baselined ? "This milestone is part of the submitted charter. Removing it is recorded with your reason." : "Remove this milestone and its tasks?"}</p>
    {baselined ? <label className={styles.field}><span>Why remove it?</span><textarea rows={2} maxLength={500} value={why} onChange={(event) => setWhy(event.target.value)} /></label> : null}
    <div><button type="button" className={styles.danger} disabled={busy || (baselined && !why.trim())} onClick={() => onConfirm(why.trim())}>Remove milestone</button><button type="button" className={styles.secondary} onClick={onCancel}>Keep it</button></div>
  </div>;
}

function AddMilestoneModal({ project, busy, onClose, onAdd }: { project: BoardProject; busy: boolean; onClose: () => void; onAdd: (body: { title: string; owner_user_ids: string[]; planned_end: string | null; reason: string }) => void }) {
  const [form, setForm] = useState({ title: "", owner_user_ids: [] as string[], planned_end: "", reason: "" });
  const afterBaseline = project.baseline_version >= 1;
  const ready = form.title.trim() && (!afterBaseline || form.reason.trim());
  return <Modal title="Add a milestone" subtitle={afterBaseline ? "The charter is locked, so this is recorded as a plan change." : undefined} onClose={onClose}
    footer={<><button type="button" className={styles.secondary} onClick={onClose}>Cancel</button><button type="submit" form="add-milestone" className={styles.primary} disabled={busy || !ready}><Plus size={16} aria-hidden="true" />Add milestone</button></>}>
    <form id="add-milestone" className={styles.panel} onSubmit={(event) => { event.preventDefault(); if (ready) onAdd({ title: form.title.trim(), owner_user_ids: form.owner_user_ids, planned_end: form.planned_end || null, reason: form.reason.trim() }); }}>
      <label className={styles.field}><span>Milestone</span><input data-autofocus value={form.title} maxLength={200} required placeholder="What will be true when this is done?" onChange={(event) => setForm({ ...form, title: event.target.value })} /></label>
      <div className={styles.two}>
        <div className={styles.field}><span>Owners</span><OwnerPicker label="New milestone owners" people={project.owner_candidates} value={form.owner_user_ids} onChange={(ids) => setForm({ ...form, owner_user_ids: ids })} /></div>
        <label className={styles.field}><span>Planned end</span><input type="date" value={form.planned_end} min={project.start_date ?? undefined} onChange={(event) => setForm({ ...form, planned_end: event.target.value })} /></label>
      </div>
      {afterBaseline ? <label className={styles.field}><span>Why add it?</span><textarea rows={2} maxLength={500} required value={form.reason} placeholder="Commissioning needs a separate safety sign-off." onChange={(event) => setForm({ ...form, reason: event.target.value })} /></label> : null}
    </form>
  </Modal>;
}

function formatShort(value: string | null) { return value ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "2-digit" }).format(new Date(`${value.slice(0, 10)}T00:00:00`)) : <span className={styles.dash}>—</span>; }

/* ---------- Timeline ---------- */

function Timeline({ project, onOpen }: { project: BoardProject; onOpen: (id: string) => void }) {
  const range = useMemo(() => {
    const days = project.milestones.flatMap((milestone) => [milestone.planned_start, milestone.planned_end, milestone.baseline_planned_end, milestone.actual_end]).filter(Boolean).map((value) => day(value as string));
    const start = project.start_date ? day(project.start_date) : Math.min(...days);
    const end = Math.max(project.target_completion_date ? day(project.target_completion_date) : 0, ...days);
    return { start, span: Math.max(1, end - start) };
  }, [project]);
  const at = (value: string | null | undefined) => value ? Math.min(100, Math.max(0, ((day(value) - range.start) / range.span) * 100)) : null;
  const today = at(new Date().toISOString().slice(0, 10));
  return <div className={styles.timeline}>
    {today !== null && today > 0 && today < 100 ? <span className={styles.today} style={{ left: `calc(12rem + (100% - 12rem) * ${today / 100})` }}><em>Today</em></span> : null}
    {project.milestones.map((milestone, index) => {
      const startAt = at(milestone.planned_start ?? project.milestones[index - 1]?.planned_end ?? project.start_date) ?? 0;
      const endAt = at(milestone.planned_end) ?? startAt;
      const baselineAt = at(milestone.baseline_planned_end);
      return <button key={milestone.id} type="button" className={styles.timelineRow} onClick={() => onOpen(milestone.id)}>
        <span className={styles.timelineLabel}><strong>{milestone.title}</strong><small>{milestone.planned_end ? formatDate(milestone.planned_end) : "No due date"}</small></span>
        <span className={styles.track}>
          <i className={styles.span} data-status={milestone.status} style={{ left: `${startAt}%`, width: `${Math.max(1.5, endAt - startAt)}%` }} />
          {baselineAt !== null && baselineAt !== endAt ? <i className={styles.baseline} style={{ left: `${baselineAt}%` }} title={`Charter due ${formatDate(milestone.baseline_planned_end ?? null)}`} /> : null}
        </span>
      </button>;
    })}
    <p className={styles.legend}><i className={styles.legendBar} />Planned<i className={styles.legendBaseline} />Charter due date</p>
  </div>;
}

function day(value: string) { return Math.floor(new Date(`${value.slice(0, 10)}T00:00:00`).getTime() / 864e5); }
function formatDate(value: string | null) { return value ? new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(`${value.slice(0, 10)}T00:00:00`)) : "Not set"; }
