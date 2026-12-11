"use client";

import { Archive, CheckCircle2, FilePenLine, FlaskConical, History, Rocket, Save, Search, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import shared from "../admin.module.css";
import { type BuilderStage, type DirectoryEmployee, type GroupOption, type NewStageKind, type Preview, type Version, type Workflow, fromLevels, fromStored, newStage, routeProblems, stageProblems, stepLabels, toLevels, toPayload } from "./builder-types";
import styles from "./builder.module.css";
import { type StepPlacement, StepInspector } from "./step-inspector";
import { WorkflowCanvas } from "./workflow-canvas";
import { ZoomFrame } from "./zoom-frame";

type Confirmation = { title: string; description: string; confirmLabel: string; run: () => Promise<void> };

async function errorText(response: Response, fallback: string) {
  const payload = await response.json().catch(() => null) as { detail?: string | Array<{ msg: string }> } | null;
  return Array.isArray(payload?.detail) ? payload.detail[0]?.msg?.replace(/^Value error, /, "") ?? fallback : payload?.detail ?? fallback;
}

const signature = (stages: BuilderStage[]) => JSON.stringify(toPayload(stages));

export function WorkflowConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [groups, setGroups] = useState<GroupOption[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [stages, setStages] = useState<BuilderStage[]>([]);
  const [base, setBase] = useState<Version | null>(null);
  const [baseSignature, setBaseSignature] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [testOpen, setTestOpen] = useState(false);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [previewSignature, setPreviewSignature] = useState("");

  const flash = (text: string, isError = false) => { setMessage(isError ? "" : text); setError(isError ? text : ""); };

  const openVersion = useCallback((version: Version) => {
    const next = version.stages.map(fromStored);
    setStages(next);
    setBase(version);
    setBaseSignature(signature(next));
    setSelected(next[0]?.uid ?? null);
    setPreview(null);
  }, []);

  const load = useCallback(async (focusVersionId?: string) => {
    try {
      const [workflowResponse, groupResponse] = await Promise.all([
        apiRequest("/admin/configuration/workflows/contracts"),
        apiRequest("/admin/configuration/approver-groups"),
      ]);
      if (workflowResponse.status === 401) return router.replace("/sign-in");
      if (workflowResponse.status === 403) return router.replace("/home");
      if (groupResponse.ok) setGroups(await groupResponse.json() as GroupOption[]);
      if (!workflowResponse.ok) { setError("The approval workflow could not be loaded."); return; }
      const loadedWorkflow = (await workflowResponse.json() as Workflow[])[0] ?? null;
      setWorkflow(loadedWorkflow);
      if (loadedWorkflow) {
        const versions = loadedWorkflow.versions;
        const focus = versions.find((version) => version.id === focusVersionId)
          ?? versions.find((version) => version.status === "draft")
          ?? versions.find((version) => version.status === "published")
          ?? versions[0];
        if (focus) openVersion(focus);
      }
    } catch {
      setError("TRANSPIRE could not reach the configuration service. Check the connection, then retry.");
    } finally {
      setLoaded(true);
    }
  }, [openVersion, router]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  const currentSignature = useMemo(() => signature(stages), [stages]);
  const dirty = currentSignature !== baseSignature;
  const labels = useMemo(() => stepLabels(stages), [stages]);
  const problems = [
    ...routeProblems(stages),
    ...stages.flatMap((stage) => stageProblems(stage).map((problem) => `Step ${labels.get(stage.uid)}: ${problem}`)),
  ];
  const selectedIndex = stages.findIndex((stage) => stage.uid === selected);
  const previewFresh = preview && previewSignature === currentSignature;
  const openDraft = workflow?.versions.find((version) => version.status === "draft") ?? null;

  /** Where the selected step sits: its level index and its index within that level. */
  const locate = (levels: BuilderStage[][]) => {
    for (let level = 0; level < levels.length; level += 1) {
      const index = levels[level].findIndex((stage) => stage.uid === selected);
      if (index >= 0) return { level, index };
    }
    return null;
  };
  const levels = toLevels(stages);
  const position = locate(levels);
  const placement: StepPlacement | null = position ? {
    label: labels.get(selected ?? "") ?? "",
    levelSize: levels[position.level].length,
    canMoveBack: levels[position.level].length > 1 ? position.index > 0 : position.level > 0,
    canMoveForward: levels[position.level].length > 1 ? position.index < levels[position.level].length - 1 : position.level < levels.length - 1,
    canRunInParallel: position.level > 0,
    count: stages.length,
  } : null;

  const insert = (index: number, source: NewStageKind, parallel: boolean) => {
    const stage = newStage(source, parallel && index > 0);
    setStages((current) => [...current.slice(0, index), stage, ...current.slice(index)]);
    setSelected(stage.uid);
  };
  const updateStage = (next: BuilderStage) => setStages((current) => current.map((stage) => stage.uid === next.uid ? next : stage));
  const reshape = (change: (levels: BuilderStage[][], at: { level: number; index: number }) => void) => setStages((current) => {
    const next = toLevels(current).map((level) => [...level]);
    const at = locate(next);
    if (!at) return current;
    change(next, at);
    return fromLevels(next);
  });
  /** In a parallel row, move left/right within it; otherwise move the whole step up/down. */
  const move = (direction: -1 | 1) => reshape((next, { level, index }) => {
    const row = next[level];
    if (row.length > 1) {
      const target = index + direction;
      if (target >= 0 && target < row.length) [row[index], row[target]] = [row[target], row[index]];
    } else {
      const target = level + direction;
      if (target >= 0 && target < next.length) [next[level], next[target]] = [next[target], next[level]];
    }
  });
  const toggleParallel = (parallel: boolean) => reshape((next, { level, index }) => {
    const [stage] = next[level].splice(index, 1);
    if (parallel && level > 0) next[level - 1].push(stage);
    else if (!parallel) next.splice(level + 1, 0, [stage]);
    else next[level].splice(index, 0, stage);
  });
  const remove = () => setStages((current) => {
    const index = current.findIndex((stage) => stage.uid === selected);
    const next = fromLevels(toLevels(current.filter((stage) => stage.uid !== selected)));
    setSelected(next[Math.max(0, index - 1)]?.uid ?? null);
    return next;
  });

  /** Save into the draft being edited; only starting from a live or retired version makes a new one. */
  const save = async (target: Version | null) => {
    if (!workflow) return;
    setBusy("save"); flash("");
    try {
      const payload = { stages: toPayload(stages) };
      const response = target
        ? await apiRequest(`/admin/configuration/workflows/${workflow.id}/versions/${target.id}`, {
          method: "PUT",
          body: JSON.stringify({ ...payload, expected_updated_at: target.id === base?.id ? base.updated_at : null }),
        })
        : await apiRequest(`/admin/configuration/workflows/${workflow.id}/versions`, { method: "POST", body: JSON.stringify(payload) });
      if (!response.ok) return flash(await errorText(response, "The draft could not be saved."), true);
      const saved = await response.json() as Version;
      flash(target ? `Draft version ${saved.version} saved.` : `Saved as draft version ${saved.version}. Test it, then publish when ready.`);
      await load(saved.id);
    } catch {
      flash("Workflow configuration is temporarily unavailable.", true);
    } finally { setBusy(""); }
  };
  const saveDraft = () => {
    if (base?.status === "draft") return void save(base);
    if (openDraft) {
      return setConfirmation({
        title: `Replace draft version ${openDraft.version}?`,
        description: `There is already a draft (version ${openDraft.version}). Saving puts these steps into it, replacing what it holds now.`,
        confirmLabel: "Replace draft",
        run: () => save(openDraft),
      });
    }
    void save(null);
  };

  const discard = (version: Version) => setConfirmation({
    title: `Discard draft version ${version.version}?`,
    description: "The draft is deleted. Live and retired versions are not affected.",
    confirmLabel: "Discard draft",
    run: async () => {
      if (!workflow) return;
      setBusy("discard"); flash("");
      try {
        const response = await apiRequest(`/admin/configuration/workflows/${workflow.id}/versions/${version.id}`, { method: "DELETE" });
        if (!response.ok) return flash(await errorText(response, "The draft could not be discarded."), true);
        flash(`Draft version ${version.version} discarded.`);
        await load(base?.id === version.id ? undefined : base?.id);
      } catch {
        flash("Workflow configuration is temporarily unavailable.", true);
      } finally { setBusy(""); }
    },
  });

  const publish = async (version: Version) => {
    if (!workflow) return;
    setBusy("publish"); flash("");
    try {
      const response = await apiRequest(`/admin/configuration/workflows/${workflow.id}/versions/${version.id}/publish`, { method: "POST" });
      if (!response.ok) return flash(await errorText(response, "The version could not be published."), true);
      flash(`Version ${version.version} is live. New ideas follow it; ideas already in review keep their version.`);
      await load(version.id);
    } catch {
      flash("Workflow publishing is temporarily unavailable.", true);
    } finally { setBusy(""); }
  };

  const runPreview = async (employee: DirectoryEmployee) => {
    setBusy("preview"); flash("");
    try {
      const response = await apiRequest("/admin/configuration/workflows/preview", { method: "POST", body: JSON.stringify({ stages: toPayload(stages), employee_id: employee.employee_id }) });
      if (!response.ok) return flash(await errorText(response, "The test could not run."), true);
      setPreview(await response.json() as Preview);
      setPreviewSignature(currentSignature);
    } catch {
      flash("Testing is temporarily unavailable.", true);
    } finally { setBusy(""); }
  };

  if (loading || !session) return <main className={shared.loading}>Loading administration</main>;

  const canPublish = base?.status === "draft" && !dirty && problems.length === 0;
  const status = !base ? null : dirty ? "unsaved" : base.status;

  return (
    <AdminShell session={session} active="workflow" eyebrow="Governance" title="Approval workflow" description="Draw the route every new idea follows. Dynamic steps come from the HR file; fixed steps go to approver groups.">
      {message || error ? <div className={shared.notices}>
        {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
        {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
      </div> : null}
      {!loaded ? <p className={styles.loadingNote}>Loading the workflow</p> : !workflow ? <p className={styles.loadingNote}>No approval workflow exists for this workspace.</p> : <>
        <div className={styles.toolbar}>
          <div className={styles.toolbarState}>
            {base ? <strong>Version {base.version}</strong> : <strong>New workflow</strong>}
            {status === "unsaved" ? <StatusPill tone="warning" icon={<FilePenLine aria-hidden="true" size={14} />}>Unsaved changes</StatusPill> : status === "published" ? <StatusPill tone="success" icon={<CheckCircle2 aria-hidden="true" size={14} />}>Live</StatusPill> : status === "draft" ? <StatusPill tone="warning" icon={<FilePenLine aria-hidden="true" size={14} />}>Draft</StatusPill> : status === "retired" ? <StatusPill icon={<Archive aria-hidden="true" size={14} />}>Retired</StatusPill> : null}
            {problems.length ? <span className={styles.toolbarProblems}>{problems.length} thing{problems.length === 1 ? "" : "s"} to fix</span> : null}
          </div>
          <div className={styles.toolbarActions}>
            <button type="button" className={styles.secondary} aria-pressed={testOpen} onClick={() => setTestOpen((value) => !value)}><FlaskConical size={16} aria-hidden="true" />Test with an employee</button>
            <button type="button" className={styles.secondary} onClick={saveDraft} disabled={busy !== "" || !dirty || problems.length > 0} title={base?.status === "draft" ? `Save into draft version ${base.version}` : openDraft ? `Replaces draft version ${openDraft.version}` : "Creates a new draft version"}><Save size={16} aria-hidden="true" />{busy === "save" ? "Saving" : base?.status === "draft" ? "Save draft" : "Save as draft"}</button>
            <button type="button" className={shared.primary} disabled={busy !== "" || !canPublish} title={dirty ? "Save your changes as a draft first" : base?.status !== "draft" ? "Only a draft can be published" : undefined} onClick={() => base && setConfirmation({ title: `Publish version ${base.version}?`, description: "New ideas will follow this route. Ideas already in review keep the version they were submitted under.", confirmLabel: "Publish", run: () => publish(base) })}><Rocket size={16} aria-hidden="true" />Publish</button>
          </div>
        </div>

        {testOpen ? <TestPanel busy={busy === "preview"} preview={preview} fresh={Boolean(previewFresh)} disabled={problems.length > 0} onRun={(employee) => void runPreview(employee)} onClear={() => setPreview(null)} /> : null}

        <div className={styles.workspace}>
          <ZoomFrame className={styles.canvasWrap}>
            <WorkflowCanvas stages={stages} groups={groups} selected={selected} preview={previewFresh ? preview.steps : null} readOnly={false} onSelect={setSelected} onInsert={insert} />
          </ZoomFrame>
          <aside className={styles.inspectorWrap}>
            {selectedIndex >= 0
              ? placement ? <StepInspector stage={stages[selectedIndex]} placement={placement} groups={groups} readOnly={false} onChange={updateStage} onMove={move} onToggleParallel={toggleParallel} onRemove={remove} /> : null
              : <p className={styles.inspectorEmpty}>Select a step to change it, or use + to add one.</p>}
          </aside>
        </div>

        <section className={styles.versions} aria-labelledby="versions-title">
          <h2 id="versions-title"><History size={16} aria-hidden="true" />Versions</h2>
          <ol>{workflow.versions.map((version) => <li key={version.id} data-current={base?.id === version.id}>
            <span><strong>Version {version.version}</strong><small>{routeSummary(version)}</small></span>
            <span className={styles.versionMeta}>{version.status === "published" ? <StatusPill tone="success">Live</StatusPill> : version.status === "draft" ? <StatusPill tone="warning">Draft</StatusPill> : <StatusPill>Retired</StatusPill>}<time>{new Date(version.published_at ?? version.created_at).toLocaleDateString()}</time></span>
            <button type="button" className={styles.linkButton} disabled={base?.id === version.id && !dirty} onClick={() => dirty ? setConfirmation({ title: "Discard unsaved changes?", description: `Your changes to the builder will be lost when you open version ${version.version}.`, confirmLabel: "Discard and open", run: async () => openVersion(version) }) : openVersion(version)}>{base?.id === version.id ? "Open" : "Open in builder"}</button>
            {version.status === "draft" ? <button type="button" className={styles.linkButton} data-tone="danger" disabled={busy !== ""} onClick={() => discard(version)}><Trash2 size={13} aria-hidden="true" /> Discard</button> : <span />}
          </li>)}</ol>
        </section>
      </>}
      <ConfirmDialog open={Boolean(confirmation)} title={confirmation?.title ?? "Confirm"} description={confirmation?.description ?? ""} confirmLabel={confirmation?.confirmLabel ?? "Confirm"} busyLabel="Working" busy={busy !== ""} onClose={() => setConfirmation(null)} onConfirm={async () => { if (!confirmation) return; await confirmation.run(); setConfirmation(null); }} />
    </AdminShell>
  );
}

/** "RM → HoD + Finance → OE": parallel steps joined with +. */
function routeSummary(version: Version) {
  const steps = version.stages.map(fromStored);
  return toLevels(steps).map((level) => level.map((stage) => stage.name).join(" + ")).join(" → ");
}

function TestPanel({ busy, preview, fresh, disabled, onRun, onClear }: { busy: boolean; preview: Preview | null; fresh: boolean; disabled: boolean; onRun: (employee: DirectoryEmployee) => void; onClear: () => void }) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<DirectoryEmployee[]>([]);
  const [chosen, setChosen] = useState<DirectoryEmployee | null>(null);
  const [searched, setSearched] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (chosen && query === chosen.display_name) return;
    const timer = window.setTimeout(async () => {
      const response = await apiRequest(`/admin/directory/employees?query=${encodeURIComponent(query)}`).catch(() => null);
      if (response?.ok) { setResults((await response.json() as DirectoryEmployee[]).filter((employee) => employee.status !== "left").slice(0, 8)); setSearched(true); setFailed(false); }
      else { setResults([]); setFailed(true); }
    }, 200);
    return () => window.clearTimeout(timer);
  }, [chosen, query]);

  return <section className={styles.testPanel} aria-label="Test the workflow with an employee">
    <div className={styles.testSearch}>
      <label htmlFor="test-employee">Employee from the HR directory</label>
      <div className={styles.searchBox}>
        <Search size={15} aria-hidden="true" />
        <input id="test-employee" value={query} placeholder="Name, employee ID or department" onChange={(event) => { setQuery(event.target.value); setChosen(null); }} autoComplete="off" />
        {chosen ? <button type="button" aria-label="Clear employee" onClick={() => { setChosen(null); setQuery(""); onClear(); }}><X size={14} aria-hidden="true" /></button> : null}
      </div>
      {!chosen && results.length ? <ul className={styles.results} role="listbox" aria-label="Matching employees">{results.map((employee) => <li key={employee.employee_id}><button type="button" role="option" aria-selected={false} onClick={() => { setChosen(employee); setQuery(employee.display_name); onRun(employee); }}>
        <strong>{employee.display_name}</strong><small>{employee.employee_id} · {employee.department || "No department"}{employee.manager_name ? ` · RM ${employee.manager_name}` : ""}{employee.hod_name ? ` · HoD ${employee.hod_name}` : ""}</small>
      </button></li>)}</ul> : null}
      {failed ? <p className={styles.testHint}>The HR directory search is unavailable. Check the connection, then try again.</p> : null}
      {!chosen && !failed && searched && !results.length ? <p className={styles.testHint}>No employees found. Load the HR file under Administration → HR directory first.</p> : null}
    </div>
    <div className={styles.testStatus} aria-live="polite">
      {busy ? "Working out the route" : disabled ? "Fix the highlighted steps to test." : preview && fresh ? <>Showing the route for <strong>{preview.employee_name}</strong> on each step.</> : preview ? <><span>The route changed since the last test.</span>{chosen ? <button type="button" className={styles.linkButton} onClick={() => onRun(chosen)}>Test again</button> : null}</> : chosen ? <><span>Ready to test <strong>{chosen.display_name}</strong>.</span><button type="button" className={styles.linkButton} onClick={() => onRun(chosen)}>Test again</button></> : "Pick an employee to see who approves each step."}
    </div>
  </section>;
}
