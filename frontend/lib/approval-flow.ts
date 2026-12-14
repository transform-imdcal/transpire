/**
 * Condition blocks in an approval workflow, the browser half of
 * backend/app/domains/ideas/route_flow.py: keep the two in step.
 *
 * `flow` orders a workflow's steps and adds Yes/No condition blocks. An empty flow means
 * every step runs, in order. When an idea is submitted the server walks the flow once with
 * the idea's facts; the submission page does the same to show the route in advance.
 */

export type ConditionField = "idea_type" | "project_category" | "impacts" | "site_id" | "department_id" | "category_id";
export type ConditionOperator = "is_any_of" | "is_none_of";
export type FlowRule = { field: ConditionField; operator: ConditionOperator; values: string[] };
export type FlowStepNode = { type: "step"; key: string };
export type FlowConditionNode = { type: "condition"; key: string; name: string; match: "all" | "any"; rules: FlowRule[]; yes: FlowNode[]; no: FlowNode[] };
export type FlowNode = FlowStepNode | FlowConditionNode;
export type IdeaFacts = Partial<Record<ConditionField, string | string[] | null | undefined>>;

export const conditionFieldLabels: Record<ConditionField, string> = {
  idea_type: "Idea type",
  project_category: "Project category",
  impacts: "SQDCP pillar",
  site_id: "Site",
  department_id: "Department",
  category_id: "Category",
};

export const pillarOptions = [
  { value: "safety", label: "Safety" },
  { value: "quality", label: "Quality" },
  { value: "delivery", label: "Delivery" },
  { value: "cost", label: "Cost" },
  { value: "productivity", label: "People" },
];
export const ideaTypeOptions = [{ value: "kaizen", label: "Kaizen" }, { value: "project", label: "Project" }];
export const projectCategoryOptions = ["Lean Six Sigma", "Improvement Project", "Capex Project"].map((value) => ({ value, label: value }));

function factSet(facts: IdeaFacts, field: ConditionField): Set<string> {
  const value = facts[field];
  if (value == null || value === "") return new Set();
  return new Set((Array.isArray(value) ? value : [value]).map((item) => String(item).toLocaleLowerCase()));
}

export function ruleMatches(rule: FlowRule, facts: IdeaFacts): boolean {
  const present = factSet(facts, rule.field);
  const hit = rule.values.some((value) => present.has(value.toLocaleLowerCase()));
  return rule.operator === "is_none_of" ? !hit : hit;
}

export function conditionMatches(node: FlowConditionNode, facts: IdeaFacts): boolean {
  if (!node.rules.length) return true;
  return node.match === "any" ? node.rules.some((rule) => ruleMatches(rule, facts)) : node.rules.every((rule) => ruleMatches(rule, facts));
}

function* walk(nodes: FlowNode[], facts: IdeaFacts): Generator<string> {
  for (const node of nodes) {
    if (node.type === "condition") yield* walk(conditionMatches(node, facts) ? node.yes : node.no, facts);
    else yield node.key;
  }
}

/** The steps one idea goes through, in order; the first is never "parallel". */
export function routeFor<T extends { key: string; parallel_with_previous?: boolean }>(stages: T[], flow: FlowNode[] | null | undefined, facts: IdeaFacts): T[] {
  const byKey = new Map(stages.map((stage) => [stage.key, stage]));
  const route = flow?.length ? [...walk(flow, facts)].map((key) => byKey.get(key)).filter((stage): stage is T => Boolean(stage)) : [...stages];
  return route.map((stage, index) => (index === 0 && stage.parallel_with_previous ? { ...stage, parallel_with_previous: false } : stage));
}

/** "Idea type is Project and SQDCP pillar is not Safety", for a condition's title line. */
export function describeCondition(node: FlowConditionNode, names: (field: ConditionField, value: string) => string): string {
  if (!node.rules.length) return "No rule yet";
  return node.rules.map((rule) => {
    const values = rule.values.map((value) => names(rule.field, value));
    const list = values.length > 2 ? `${values.slice(0, 2).join(", ")} +${values.length - 2}` : values.join(" or ");
    return `${conditionFieldLabels[rule.field]} ${rule.operator === "is_none_of" ? "is not" : "is"} ${list || "…"}`;
  }).join(node.match === "any" ? " or " : " and ");
}
