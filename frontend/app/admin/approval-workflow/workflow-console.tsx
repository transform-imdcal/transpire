"use client";

import { Archive, CheckCircle2, FilePenLine, FlaskConical, History, Rocket, Save, Search, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { StatusPill } from "@/components/ui/workspace";
import { SelectField } from "@/components/ui/select-field";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import shared from "../admin.module.css";
import { type ConditionField, ideaTypeOptions, pillarOptions, projectCategoryOptions } from "@/lib/approval-flow";
import { type BuilderStage, type DirectoryEmployee, type GroupOption, type Preview, type SeqItem, type SeqPath, type TreeCondition, type TreeNode, type Version, type Workflow, allConditions, conditionProblems, findNode, flowPayload, fromItems, fromStored, getSequence, hasConditions, newCondition, newStage, orderedStages, sequenceItems, stageKeys, stageProblems, toPayload, treeFromStored, treeLabels, treeProblems, treeStepUids, updateCondition, updateSequence } from "./builder-types";
import styles from "./builder.module.css";
import { ConditionInspector, type ValueOption } from "./condition-inspector";
import { type StepPlacement, StepInspector } from "./step-inspector";
import { type InsertKind, WorkflowCanvas } from "./workflow-canvas";
import { ZoomFrame } from "./zoom-frame";

type Confirmation = { title: string; description: string; confirmLabel: string; run: () => Promise<void> };

async function errorText(response: Response, fallback: string) {
  const payload = await response.json().catch(() => null) as { detail?: string | Array<{ msg: string }> } | null;
  return Array.isArray(payload?.detail) ? payload.detail[0]?.msg?.replace(/^Value error, /, "") ?? fallback : payload?.detail ?? fallback;
}

type CatalogItem = { id: string; name: string; guidance?: Record<string, string> };
type Catalog = { sites: CatalogItem[]; departments: CatalogItem[]; categories: CatalogItem[] };
export type SampleIdea = { idea_type: "kaizen" | "project"; project_category: string; impacts: string[] };

/** What is saved: the steps in drawing order and, when there are conditions, the flow. */
function payloadFor(tree: TreeNode[], stages: BuilderStage[]) {
  const ordered = orderedStages(tree, stages);
  const keys = stageKeys(ordered);
  return { stages: toPayload(ordered), flow: flowPayload(tree, (uid) => keys.get(uid) ?? "step") };
}
const signature = (tree: TreeNode[], stages: BuilderStage[]) => JSON.stringify(payloadFor(tree, stages));

export function WorkflowConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [groups, setGroups] = useState<GroupOption[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [stages, setStages] = useState<BuilderStage[]>([]);
  const [tree, setTree] = useState<TreeNode[]>([]);
  const [catalog, setCatalog] = useState<Catalog>({ sites: [], departments: [], categories: [] });
  const [sample, setSample] = useState<SampleIdea>({ idea_type: "kaizen", project_category: "", impacts: [] });
  const [base, setBase] = useState<Version | null>(null);
  const [baseSignature, setBaseSignature] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const closeDrawer = useCallback(() => setSelected(null), []);
  useEffect(() => {
    if (!selected) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !document.querySelector("[role=dialog][aria-modal=true]")) setSelected(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [selected]);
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
    const nextTree = treeFromStored(version.flow, next);
    setStages(next);
    setTree(nextTree);
    setBase(version);
    setBaseSignature(signature(nextTree, next));
    setSelected(null);
    setPreview(null);
  }, []);

  const load = useCallback(async (focusVersionId?: string) => {
    try {
      const [workflowResponse, groupResponse, catalogResponse] = await Promise.all([
        apiRequest("/admin/configuration/workflows/contracts"),
        apiRequest("/admin/configuration/approver-groups"),
        apiRequest("/ideas/submission-catalog"),
      ]);
      if (catalogResponse.ok) setCatalog(await catalogResponse.json() as Catalog);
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

  const currentSignature = useMemo(() => signature(tree, stages), [stages, tree]);
  const dirty = currentSignature !== baseSignature;
  const stageByUid = useMemo(() => new Map(stages.map((stage) => [stage.uid, stage])), [stages]);
  const labels = useMemo(() => treeLabels(tree, stageByUid), [stageByUid, tree]);
  const conditions = allConditions(tree);
  const problems = [
    ...treeProblems(tree, stages),
    ...stages.flatMap((stage) => stageProblems(stage).map((problem) => `Step ${labels.get(stage.uid)}: ${problem}`)),
    ...conditions.flatMap((node) => conditionProblems(node).map((problem) => `${node.name || "Condition"}: ${problem}`)),
  ];
  const selectedIndex = stages.findIndex((stage) => stage.uid === selected);
  const selectedCondition = conditions.find((node) => node.uid === selected) ?? null;
  const previewFresh = preview && previewSignature === `${currentSignature}|${JSON.stringify(sample)}`;
  /** Test results by step uid (new steps only get their key when saved). */
  const previewByKey = useMemo(() => {
    if (!preview) return null;
    const keys = stageKeys(orderedStages(tree, stages));
    const byKey = new Map(preview.steps.map((step) => [step.key, step]));
    const result = new Map<string, Preview["steps"][number]>();
    for (const stage of stages) {
      const step = byKey.get(keys.get(stage.uid) ?? "");
      if (step) result.set(stage.uid, step);
    }
    return result;
  }, [preview, stages, tree]);
  const openDraft = workflow?.versions.find((version) => version.status === "draft") ?? null;

  /** The selected node's sequence as items, and where it sits in them. */
  const locate = (currentTree: TreeNode[], currentStages: BuilderStage[], uid: string | null) => {
    if (!uid) return null;
    const found = findNode(currentTree, uid);
    if (!found) return null;
    const sequence = getSequence(currentTree, found.path) ?? [];
    const items = sequenceItems(sequence, new Map(currentStages.map((stage) => [stage.uid, stage])));
    for (let item = 0; item < items.length; item += 1) {
      const entry = items[item];
      const index = entry.kind === "level" ? entry.uids.indexOf(uid) : entry.node.uid === uid ? 0 : -1;
      if (index >= 0) return { path: found.path, items, item, index };
    }
    return null;
  };
  const position = locate(tree, stages, selected);
  const positionItem = position ? position.items[position.item] : null;
  const levelSize = positionItem?.kind === "level" ? positionItem.uids.length : 1;
  const placement: StepPlacement | null = position && positionItem?.kind === "level" ? {
    label: labels.get(selected ?? "") ?? "",
    levelSize,
    canMoveBack: levelSize > 1 ? position.index > 0 : position.item > 0,
    canMoveForward: levelSize > 1 ? position.index < levelSize - 1 : position.item < position.items.length - 1,
    canRunInParallel: position.item > 0 && position.items[position.item - 1].kind === "level",
    count: stages.length,
  } : null;

  /** Apply a change to the items of the selected node's sequence. */
  const reshape = (change: (items: SeqItem[], at: { item: number; index: number }) => SeqItem[] | void) => {
    const at = locate(tree, stages, selected);
    if (!at) return;
    const items: SeqItem[] = at.items.map((entry) => entry.kind === "level" ? { kind: "level", uids: [...entry.uids] } : entry);
    const next = (change(items, at) ?? items).filter((entry) => entry.kind === "condition" || entry.uids.length);
    const { sequence, parallel } = fromItems(next);
    setTree((current) => updateSequence(current, at.path, () => sequence));
    setStages((current) => current.map((stage) => parallel.has(stage.uid) && parallel.get(stage.uid) !== stage.parallel_with_previous ? { ...stage, parallel_with_previous: Boolean(parallel.get(stage.uid)) } : stage));
  };

  const insert = (path: SeqPath, index: number, kind: InsertKind, parallel: boolean) => {
    const node: TreeNode = kind === "condition" ? newCondition() : { kind: "step", uid: "" };
    if (kind !== "condition") {
      const sequence = getSequence(tree, path) ?? [];
      const before = sequence[index - 1];
      const stage = newStage(kind, parallel && before?.kind === "step");
      (node as { uid: string }).uid = stage.uid;
      setStages((current) => [...current, stage]);
    }
    setTree((current) => updateSequence(current, path, (sequence) => [...sequence.slice(0, index), node, ...sequence.slice(index)]));
    setSelected(node.uid);
  };
  const updateStage = (next: BuilderStage) => setStages((current) => current.map((stage) => stage.uid === next.uid ? next : stage));
  /** In a parallel row, move left/right within it; otherwise move the step or block up/down. */
  const move = (direction: -1 | 1) => reshape((items, { item, index }) => {
    const entry = items[item];
    if (entry.kind === "level" && entry.uids.length > 1) {
      const target = index + direction;
      if (target >= 0 && target < entry.uids.length) [entry.uids[index], entry.uids[target]] = [entry.uids[target], entry.uids[index]];
      return;
    }
    const target = item + direction;
    if (target >= 0 && target < items.length) [items[item], items[target]] = [items[target], items[item]];
  });
  const toggleParallel = (parallel: boolean) => reshape((items, { item, index }) => {
    const entry = items[item];
    if (entry.kind !== "level") return;
    const [uid] = entry.uids.splice(index, 1);
    const previous = items[item - 1];
    if (parallel && previous?.kind === "level") previous.uids.push(uid);
    else if (!parallel) items.splice(item + 1, 0, { kind: "level", uids: [uid] });
    else entry.uids.splice(index, 0, uid);
  });
  const remove = () => {
    if (!selected) return;
    const found = findNode(tree, selected);
    const gone = new Set(found?.node.kind === "condition" ? treeStepUids([found.node]) : [selected]);
    reshape((items, { item, index }) => {
      const entry = items[item];
      if (entry.kind === "level") entry.uids.splice(index, 1);
      else items.splice(item, 1);
    });
    setStages((current) => current.filter((stage) => !gone.has(stage.uid)));
    setSelected(null);
  };
  const removeCondition = () => {
    if (!selectedCondition) return;
    const count = treeStepUids([selectedCondition]).length;
    if (!count) return remove();
    setConfirmation({
      title: `Remove "${selectedCondition.name || "this condition"}"?`,
      description: `The condition and the ${count} step${count === 1 ? "" : "s"} in its Yes and No branches are removed from this draft.`,
      confirmLabel: "Remove condition",
      run: async () => remove(),
    });
  };
  const updateConditionNode = (next: TreeCondition) => setTree((current) => updateCondition(current, next));
  const valueOptions: Record<ConditionField, ValueOption[]> = {
    idea_type: ideaTypeOptions,
    project_category: projectCategoryOptions,
    impacts: pillarOptions,
    site_id: catalog.sites.map((item) => ({ value: item.id, label: item.name })),
    department_id: catalog.departments.map((item) => ({ value: item.id, label: item.name })),
    category_id: catalog.categories.map((item) => ({ value: item.id, label: item.name, detail: pillarOptions.find((pillar) => pillar.value === (item.guidance?.pillar ?? "cost"))?.label })),
  };
  const valueName = (field: ConditionField, value: string) => valueOptions[field].find((option) => option.value === value)?.label ?? value;

  /** Save into the draft being edited; only starting from a live or retired version makes a new one. */
  const save = async (target: Version | null) => {
    if (!workflow) return;
    setBusy("save"); flash("");
    try {
      const payload = payloadFor(tree, stages);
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
      const response = await apiRequest("/admin/configuration/workflows/preview", { method: "POST", body: JSON.stringify({ ...payloadFor(tree, stages), employee_id: employee.employee_id, idea: { ...sample, project_category: sample.idea_type === "project" ? sample.project_category || null : null } }) });
      if (!response.ok) return flash(await errorText(response, "The test could not run."), true);
      setPreview(await response.json() as Preview);
      setPreviewSignature(`${currentSignature}|${JSON.stringify(sample)}`);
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

        {testOpen ? <TestPanel busy={busy === "preview"} preview={preview} fresh={Boolean(previewFresh)} disabled={problems.length > 0} conditional={hasConditions(tree)} sample={sample} onSample={setSample} onRun={(employee) => void runPreview(employee)} onClear={() => setPreview(null)} /> : null}

        <p className={styles.canvasHint}>Click a step or condition to change it; use + to add one. Conditions send Kaizens and Projects (or any pillar, site or category) down different routes.</p>
        <div className={styles.workspace} data-drawer={selectedIndex >= 0 || Boolean(selectedCondition && position)}>
          <ZoomFrame className={styles.canvasWrap}>
            <WorkflowCanvas tree={tree} stages={stages} labels={labels} groups={groups} selected={selected} preview={previewFresh ? previewByKey : null} readOnly={false} valueName={valueName} onSelect={setSelected} onInsert={insert} />
          </ZoomFrame>
          <aside className={styles.drawer} data-open={selectedIndex >= 0 || Boolean(selectedCondition && position)} aria-label="Selected item settings">
            {selectedIndex >= 0
              ? placement ? <StepInspector key={stages[selectedIndex].uid} stage={stages[selectedIndex]} placement={placement} groups={groups} readOnly={false} onChange={updateStage} onMove={move} onToggleParallel={toggleParallel} onRemove={remove} onClose={closeDrawer} /> : null
              : selectedCondition && position ? <ConditionInspector node={selectedCondition} options={valueOptions} readOnly={false} canMoveBack={position.item > 0} canMoveForward={position.item < position.items.length - 1} branchSteps={treeStepUids([selectedCondition]).length} onChange={updateConditionNode} onMove={move} onRemove={removeCondition} onClose={closeDrawer} />
              : null}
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

/** "RM → HoD + Finance → OE": parallel steps joined with +; conditions as "if … ". */
function routeSummary(version: Version) {
  const steps = version.stages.map(fromStored);
  const tree = treeFromStored(version.flow, steps);
  const byUid = new Map(steps.map((stage) => [stage.uid, stage]));
  const describe = (sequence: TreeNode[]): string => sequenceItems(sequence, byUid).map((item) => item.kind === "level"
    ? item.uids.map((uid) => byUid.get(uid)?.name ?? "").join(" + ")
    : `${item.node.name || "Condition"}? (${describe(item.node.yes) || "–"} | ${describe(item.node.no) || "–"})`).join(" → ");
  return describe(tree);
}

function TestPanel({ busy, preview, fresh, disabled, conditional, sample, onSample, onRun, onClear }: { busy: boolean; preview: Preview | null; fresh: boolean; disabled: boolean; conditional: boolean; sample: SampleIdea; onSample: (sample: SampleIdea) => void; onRun: (employee: DirectoryEmployee) => void; onClear: () => void }) {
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
    {conditional ? <div className={styles.testIdea}>
      <div><span className={styles.settingLabel}>Sample idea type</span><div className={styles.segmented} role="radiogroup" aria-label="Sample idea type">{ideaTypeOptions.map((option) => <button key={option.value} type="button" role="radio" aria-checked={sample.idea_type === option.value} onClick={() => onSample({ ...sample, idea_type: option.value as SampleIdea["idea_type"] })}>{option.label}</button>)}</div></div>
      {sample.idea_type === "project" ? <div><SelectField id="sample-project-category" name="sample_project_category" label="Project category" value={sample.project_category} onChange={(value) => onSample({ ...sample, project_category: value })} options={[{ value: "", label: "Any" }, ...projectCategoryOptions]} /></div> : null}
      <div><span className={styles.settingLabel}>SQDCP pillars</span><div className={styles.valueChips}>{pillarOptions.map((option) => { const on = sample.impacts.includes(option.value); return <button key={option.value} type="button" aria-pressed={on} onClick={() => onSample({ ...sample, impacts: on ? sample.impacts.filter((value) => value !== option.value) : [...sample.impacts, option.value] })}>{option.label}</button>; })}</div></div>
    </div> : null}
    <div className={styles.testStatus} aria-live="polite">
      {busy ? "Working out the route" : disabled ? "Fix the highlighted steps to test." : preview && fresh ? <>Showing the route for <strong>{preview.employee_name}</strong> on each step.</> : preview ? <><span>The route changed since the last test.</span>{chosen ? <button type="button" className={styles.linkButton} onClick={() => onRun(chosen)}>Test again</button> : null}</> : chosen ? <><span>Ready to test <strong>{chosen.display_name}</strong>.</span><button type="button" className={styles.linkButton} onClick={() => onRun(chosen)}>Test again</button></> : "Pick an employee to see who approves each step."}
    </div>
  </section>;
}
