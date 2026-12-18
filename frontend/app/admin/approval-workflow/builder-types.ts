import type { ConditionField, FlowNode, FlowRule } from "@/lib/approval-flow";

export type StageSource = "dynamic" | "group" | "person";
export type Relationship = "reporting_manager" | "hod" | "department_head";
export type StageMode = "any" | "round_robin" | "all_sequential" | "all_parallel";
export type UnresolvedRule = "skip" | "fallback_group" | "fallback_admin";
export type NotifyKind = "none" | "group" | "hods_same_location" | "hods_all";

/** One step as drawn in the builder; `uid` only identifies the box on screen. */
export type BuilderStage = {
  uid: string;
  /** Creation order; keeps generated keys stable when steps are reordered. */
  born: number;
  key: string;
  name: string;
  source: StageSource;
  relationship: Relationship | null;
  /** Department head steps: a named department; null is the submitter's own. */
  department_id: string | null;
  group_id: string | null;
  assignee_membership_id: string | null;
  assignee_name?: string | null;
  mode: StageMode;
  on_unresolved: UnresolvedRule;
  fallback_group_id: string | null;
  skip_if_same_as_previous: boolean;
  notify_kind: NotifyKind;
  notify_group_id: string | null;
  sla_hours: number;
  /** Runs at the same time as the step before it (same level). */
  parallel_with_previous: boolean;
};

export type StoredStage = Omit<BuilderStage, "uid" | "born"> & { group_name?: string | null; fallback_group_name?: string | null; notify_group_name?: string | null; required?: boolean };
export type Version = { id: string; version: number; status: "draft" | "published" | "retired"; stages: StoredStage[]; flow?: FlowNode[]; published_at: string | null; created_at: string; updated_at: string | null };
export type Assignee = { membership_id: string; display_name: string; email: string; status: "active" | "pending" };
export type Workflow = { id: string; key: string; name: string; description: string; is_active: boolean; versions: Version[] };
export type GroupOption = { id: string; name: string; purpose: "approval" | "notification"; is_active: boolean; members: { display_name: string; status: string }[] };
export type PreviewStep = { key: string; name: string; level: number; outcome: "assigned" | "skipped" | "not_on_route"; mode: string; approvers: { display_name: string; email: string | null }[]; note: string };
export type Preview = { employee_name: string; employee_email: string | null; steps: PreviewStep[] };
export type DirectoryEmployee = { employee_id: string; display_name: string; email: string | null; department: string; status: string; manager_name: string | null; hod_name: string | null };

export const relationshipLabels: Record<Relationship, { title: string; detail: string }> = {
  reporting_manager: { title: "Reporting manager", detail: "The submitter's manager in the HR file" },
  hod: { title: "Functional head", detail: "The HoD column of the HR file, often the head of a function" },
  department_head: { title: "Department head", detail: "Set under Approvals → Department heads, by site, country or group" },
};

export const modeLabels: Record<StageMode, { title: string; detail: string }> = {
  any: { title: "Any one", detail: "Everyone is asked; the first decision counts" },
  round_robin: { title: "Round robin", detail: "One person, taking turns across ideas" },
  all_sequential: { title: "All, in sequence", detail: "Everyone approves, one after another" },
  all_parallel: { title: "All, in parallel", detail: "Everyone approves, at the same time" },
};

export const notifyLabels: Record<NotifyKind, { title: string; detail: string }> = {
  none: { title: "No one", detail: "Only the approvers are told" },
  group: { title: "A user group", detail: "Everyone in the chosen group" },
  hods_same_location: { title: "Other HoDs, same location", detail: "HoDs from the HR file at the submitter's location" },
  hods_all: { title: "All other HoDs", detail: "Every HoD in the HR file. Can be a lot of email" },
};

export const unresolvedLabels: Record<UnresolvedRule, string> = {
  skip: "Skip this step",
  fallback_group: "Send to another group",
  fallback_admin: "Send to a Workspace Admin",
};

let counter = 0;
const nextBorn = () => (counter += 1);
export const newUid = () => `step-${Date.now().toString(36)}-${(counter += 1)}`;

export const slugify = (value: string) => value.toLocaleLowerCase().trim().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "step";

export type NewStageKind = "dynamic" | "group" | "person";

export function newStage(source: NewStageKind, parallel = false): BuilderStage {
  return {
    uid: newUid(),
    born: nextBorn(),
    key: "",
    name: source === "dynamic" ? "Reporting manager" : "",
    source,
    relationship: source === "dynamic" ? "reporting_manager" : null,
    department_id: null,
    group_id: null,
    assignee_membership_id: null,
    mode: "any",
    on_unresolved: "skip",
    fallback_group_id: null,
    skip_if_same_as_previous: true,
    notify_kind: "none",
    notify_group_id: null,
    sla_hours: 48,
    parallel_with_previous: parallel,
  };
}

export function fromStored(stage: StoredStage): BuilderStage {
  return {
    uid: newUid(),
    born: nextBorn(),
    key: stage.key,
    name: stage.name,
    source: (stage.source ?? (stage.assignee_membership_id ? "person" : "group")) as StageSource,
    relationship: stage.relationship ?? null,
    department_id: stage.department_id ?? null,
    group_id: stage.group_id ?? null,
    assignee_membership_id: stage.assignee_membership_id ?? null,
    assignee_name: stage.assignee_name ?? null,
    mode: stage.mode ?? "any",
    on_unresolved: stage.on_unresolved ?? "skip",
    fallback_group_id: stage.fallback_group_id ?? null,
    skip_if_same_as_previous: stage.skip_if_same_as_previous ?? true,
    notify_kind: stage.notify_kind ?? "none",
    notify_group_id: stage.notify_group_id ?? null,
    sla_hours: stage.sla_hours ?? 48,
    parallel_with_previous: Boolean(stage.parallel_with_previous),
  };
}

/** Steps grouped into levels: the steps of one level run at the same time. */
export function toLevels(stages: BuilderStage[]): BuilderStage[][] {
  const levels: BuilderStage[][] = [];
  stages.forEach((stage, index) => {
    if (index > 0 && stage.parallel_with_previous) levels[levels.length - 1].push(stage);
    else levels.push([stage]);
  });
  return levels;
}

/** Flatten levels back to the stored order, setting each step's parallel flag. */
export function fromLevels(levels: BuilderStage[][]): BuilderStage[] {
  return levels.filter((level) => level.length).flatMap((level) => level.map((stage, index) => (
    stage.parallel_with_previous === index > 0 ? stage : { ...stage, parallel_with_previous: index > 0 }
  )));
}

/** "2" for a step alone in level 2, "2A" / "2B" for parallel steps. */
export function stepLabels(stages: BuilderStage[]): Map<string, string> {
  const labels = new Map<string, string>();
  toLevels(stages).forEach((level, levelIndex) => level.forEach((stage, index) => {
    labels.set(stage.uid, level.length > 1 ? `${levelIndex + 1}${String.fromCharCode(65 + index)}` : `${levelIndex + 1}`);
  }));
  return labels;
}

/** Problems with the route as a whole, shown before the server would refuse to publish. */
export function routeProblems(stages: BuilderStage[]): string[] {
  if (!stages.length) return ["Add at least one step"];
  return stages.some((stage) => stage.source !== "dynamic")
    ? []
    : ["Add a fixed group or named person: reporting manager and HoD steps are skipped when nobody is found, so they cannot be the only approvers"];
}

/** What still needs choosing before a step can be saved; empty when complete. */
export function stageProblems(stage: BuilderStage): string[] {
  const problems: string[] = [];
  if (stage.name.trim().length < 2) problems.push("Name the step");
  if (stage.source === "dynamic" && !stage.relationship) problems.push("Choose who approves");
  if (stage.source === "group" && !stage.group_id) problems.push("Choose an approver group");
  if (stage.source === "person" && !stage.assignee_membership_id) problems.push("Choose a person");
  if (stage.source !== "dynamic" && stage.on_unresolved === "fallback_group" && !stage.fallback_group_id) problems.push("Choose the fallback group");
  if (stage.source === "group" && stage.on_unresolved === "fallback_group" && stage.fallback_group_id && stage.fallback_group_id === stage.group_id) problems.push("Pick a fallback group other than the approval group");
  if (stage.notify_kind === "group" && !stage.notify_group_id) problems.push("Choose the group to notify");
  if (!Number.isFinite(stage.sla_hours) || stage.sla_hours < 1) problems.push("Set a response time");
  return problems;
}

/**
 * Stage keys must be unique. Saved steps keep theirs; new steps get one from their name,
 * assigned in the order they were added so reordering never swaps keys.
 */
export function stageKeys(stages: BuilderStage[]): Map<string, string> {
  const used = new Set(stages.filter((stage) => stage.key).map((stage) => stage.key));
  const keys = new Map<string, string>(stages.filter((stage) => stage.key).map((stage) => [stage.uid, stage.key]));
  for (const stage of [...stages].filter((item) => !item.key).sort((a, b) => a.born - b.born)) {
    const base = slugify(stage.name).slice(0, 72);
    let key = base.length >= 2 ? base : `step_${base}`;
    const root = key;
    for (let suffix = 2; used.has(key); suffix += 1) key = `${root}_${suffix}`;
    used.add(key);
    keys.set(stage.uid, key);
  }
  return keys;
}

export function toPayload(stages: BuilderStage[]) {
  const keys = stageKeys(stages);
  return stages.map((stage, index) => {
    const key = stage.key || keys.get(stage.uid) || "step";
    return {
      key,
      name: stage.name.trim(),
      source: stage.source,
      relationship: stage.source === "dynamic" ? stage.relationship : null,
      department_id: stage.source === "dynamic" && stage.relationship === "department_head" ? stage.department_id : null,
      group_id: stage.source === "group" ? stage.group_id : null,
      assignee_membership_id: stage.source === "person" ? stage.assignee_membership_id : null,
      mode: stage.source === "group" ? stage.mode : "any",
      on_unresolved: stage.source === "dynamic" ? "skip" : stage.on_unresolved,
      fallback_group_id: stage.source !== "dynamic" && stage.on_unresolved === "fallback_group" ? stage.fallback_group_id : null,
      skip_if_same_as_previous: stage.skip_if_same_as_previous,
      notify_kind: stage.notify_kind,
      notify_group_id: stage.notify_kind === "group" ? stage.notify_group_id : null,
      sla_hours: stage.sla_hours,
      required: true,
      parallel_with_previous: index > 0 && stage.parallel_with_previous,
    };
  });
}

/* Condition blocks ------------------------------------------------------------------------
 * The canvas is a tree: a sequence of steps and condition blocks, each condition holding a
 * Yes and a No sequence. Steps themselves stay in the flat `stages` list; the tree only
 * refers to them by `uid`. With no condition anywhere the stored flow is empty (linear).
 */

export type TreeStep = { kind: "step"; uid: string };
export type TreeCondition = { kind: "condition"; uid: string; key: string; name: string; match: "all" | "any"; rules: FlowRule[]; yes: TreeNode[]; no: TreeNode[] };
export type TreeNode = TreeStep | TreeCondition;
/** Where a sequence lives: [] is the main route; ["c1", "yes"] the Yes branch of c1. */
export type SeqPath = Array<string>;

export const linearTree = (stages: BuilderStage[]): TreeNode[] => stages.map((stage) => ({ kind: "step", uid: stage.uid }));

export function newCondition(): TreeCondition {
  const uid = newUid();
  return { kind: "condition", uid, key: `condition_${uid.replace(/[^a-z0-9]/g, "")}`, name: "Is it a project?", match: "all", rules: [{ field: "idea_type", operator: "is_any_of", values: ["project"] }], yes: [], no: [] };
}

/** Build the tree from a stored version: flow nodes name steps by key. */
export function treeFromStored(flow: FlowNode[] | undefined, stages: BuilderStage[]): TreeNode[] {
  if (!flow?.length) return linearTree(stages);
  const byKey = new Map(stages.map((stage) => [stage.key, stage.uid]));
  const placed = new Set<string>();
  const build = (nodes: FlowNode[]): TreeNode[] => nodes.flatMap((node): TreeNode[] => {
    if (node.type === "condition") return [{ kind: "condition", uid: newUid(), key: node.key, name: node.name, match: node.match ?? "all", rules: node.rules ?? [], yes: build(node.yes ?? []), no: build(node.no ?? []) }];
    const uid = byKey.get(node.key);
    if (!uid || placed.has(uid)) return [];
    placed.add(uid);
    return [{ kind: "step", uid }];
  });
  const tree = build(flow);
  // Any step the flow forgot goes at the end, so nothing silently disappears.
  return [...tree, ...stages.filter((stage) => !placed.has(stage.uid)).map((stage): TreeNode => ({ kind: "step", uid: stage.uid }))];
}

export const hasConditions = (tree: TreeNode[]): boolean => tree.some((node) => node.kind === "condition");

/** Step uids in drawing order (depth first, Yes before No). */
export function treeStepUids(tree: TreeNode[]): string[] {
  return tree.flatMap((node) => node.kind === "step" ? [node.uid] : [...treeStepUids(node.yes), ...treeStepUids(node.no)]);
}

export function getSequence(tree: TreeNode[], path: SeqPath): TreeNode[] | null {
  let sequence = tree;
  for (let index = 0; index < path.length; index += 2) {
    const node = sequence.find((item) => item.uid === path[index]);
    if (!node || node.kind !== "condition") return null;
    sequence = path[index + 1] === "no" ? node.no : node.yes;
  }
  return sequence;
}

/** A copy of the tree with the sequence at `path` replaced by `change(sequence)`. */
export function updateSequence(tree: TreeNode[], path: SeqPath, change: (sequence: TreeNode[]) => TreeNode[]): TreeNode[] {
  if (!path.length) return change(tree);
  const [uid, branch, ...rest] = path;
  return tree.map((node) => node.uid !== uid || node.kind !== "condition" ? node : { ...node, [branch === "no" ? "no" : "yes"]: updateSequence(branch === "no" ? node.no : node.yes, rest, change) });
}

/** The sequence containing a node, and its index there. */
export function findNode(tree: TreeNode[], uid: string, path: SeqPath = []): { path: SeqPath; index: number; node: TreeNode } | null {
  for (let index = 0; index < tree.length; index += 1) {
    const node = tree[index];
    if (node.uid === uid) return { path, index, node };
    if (node.kind === "condition") {
      const found = findNode(node.yes, uid, [...path, node.uid, "yes"]) ?? findNode(node.no, uid, [...path, node.uid, "no"]);
      if (found) return found;
    }
  }
  return null;
}

export function updateCondition(tree: TreeNode[], next: TreeCondition): TreeNode[] {
  return tree.map((node) => node.kind !== "condition" ? node : node.uid === next.uid ? next : { ...node, yes: updateCondition(node.yes, next), no: updateCondition(node.no, next) });
}

/** One group of consecutive steps that run together, or a condition block. */
export type SeqItem = { kind: "level"; uids: string[] } | { kind: "condition"; node: TreeCondition };

/** A sequence as levels: a step marked parallel joins the step right before it. */
export function sequenceItems(sequence: TreeNode[], stageByUid: Map<string, BuilderStage>): SeqItem[] {
  const items: SeqItem[] = [];
  for (const node of sequence) {
    if (node.kind === "condition") { items.push({ kind: "condition", node }); continue; }
    const last = items[items.length - 1];
    if (stageByUid.get(node.uid)?.parallel_with_previous && last?.kind === "level") last.uids.push(node.uid);
    else items.push({ kind: "level", uids: [node.uid] });
  }
  return items;
}

/** Back from items to a sequence; returns the parallel flag each step should have. */
export function fromItems(items: SeqItem[]): { sequence: TreeNode[]; parallel: Map<string, boolean> } {
  const sequence: TreeNode[] = [];
  const parallel = new Map<string, boolean>();
  for (const item of items) {
    if (item.kind === "condition") { sequence.push(item.node); continue; }
    item.uids.forEach((uid, index) => { sequence.push({ kind: "step", uid }); parallel.set(uid, index > 0); });
  }
  return { sequence, parallel };
}

/** Labels "1", "2A", "2B" across the main route; branch steps get "Y1"/"N1" style per condition. */
export function treeLabels(tree: TreeNode[], stageByUid: Map<string, BuilderStage>, prefix = ""): Map<string, string> {
  const labels = new Map<string, string>();
  let level = 0;
  for (const item of sequenceItems(tree, stageByUid)) {
    level += 1;
    if (item.kind === "level") item.uids.forEach((uid, index) => labels.set(uid, `${prefix}${level}${item.uids.length > 1 ? String.fromCharCode(65 + index) : ""}`));
    else {
      for (const [uid, label] of treeLabels(item.node.yes, stageByUid, `${prefix}${level}Y.`)) labels.set(uid, label);
      for (const [uid, label] of treeLabels(item.node.no, stageByUid, `${prefix}${level}N.`)) labels.set(uid, label);
    }
  }
  return labels;
}

/** Every list of step uids an idea could take. */
export function treePaths(tree: TreeNode[]): string[][] {
  let paths: string[][] = [[]];
  for (const node of tree) {
    if (node.kind === "step") paths = paths.map((path) => [...path, node.uid]);
    else {
      const options = [...treePaths(node.yes), ...treePaths(node.no)];
      paths = paths.flatMap((head) => options.map((tail) => [...head, ...tail])).slice(0, 256);
    }
  }
  return paths;
}

export function conditionProblems(node: TreeCondition): string[] {
  const problems: string[] = [];
  if (!node.name.trim()) problems.push("Name the condition");
  if (!node.rules.length) problems.push("Add at least one rule");
  if (node.rules.some((rule) => !rule.values.length)) problems.push("Pick a value for every rule");
  if (!node.yes.length && !node.no.length) problems.push("Add a step to Yes or No");
  return problems;
}

export function allConditions(tree: TreeNode[]): TreeCondition[] {
  return tree.flatMap((node) => node.kind === "condition" ? [node, ...allConditions(node.yes), ...allConditions(node.no)] : []);
}

/** Route-wide problems: every possible route needs a fixed approver. */
export function treeProblems(tree: TreeNode[], stages: BuilderStage[]): string[] {
  if (!stages.length) return ["Add at least one step"];
  const fixed = new Set(stages.filter((stage) => stage.source !== "dynamic").map((stage) => stage.uid));
  const paths = treePaths(tree);
  if (paths.some((path) => !path.some((uid) => fixed.has(uid)))) {
    return [hasConditions(tree)
      ? "Every branch needs a fixed group or named person somewhere on its route: reporting manager and HoD steps are skipped when nobody is found"
      : "Add a fixed group or named person: reporting manager and HoD steps are skipped when nobody is found, so they cannot be the only approvers"];
  }
  return [];
}

/** The stored flow: empty when there is no condition, else the tree with step keys. */
export function flowPayload(tree: TreeNode[], keyOf: (uid: string) => string): FlowNode[] {
  if (!hasConditions(tree)) return [];
  const build = (nodes: TreeNode[]): FlowNode[] => nodes.map((node): FlowNode => node.kind === "step"
    ? { type: "step", key: keyOf(node.uid) }
    : { type: "condition", key: node.key, name: node.name.trim(), match: node.match, rules: node.rules, yes: build(node.yes), no: build(node.no) });
  return build(tree);
}

export type { ConditionField };

/** Stages in drawing order, a step marked parallel only when a step sits right before it. */
export function orderedStages(tree: TreeNode[], stages: BuilderStage[]): BuilderStage[] {
  const byUid = new Map(stages.map((stage) => [stage.uid, stage]));
  const out: BuilderStage[] = [];
  const visit = (sequence: TreeNode[]) => {
    for (const item of sequenceItems(sequence, byUid)) {
      if (item.kind === "condition") { visit(item.node.yes); visit(item.node.no); continue; }
      item.uids.forEach((uid, index) => {
        const stage = byUid.get(uid);
        if (stage) out.push(stage.parallel_with_previous === index > 0 ? stage : { ...stage, parallel_with_previous: index > 0 });
      });
    }
  };
  visit(tree);
  return out;
}
