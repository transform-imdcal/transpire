"use client";

import { ArrowDown, ArrowUp, GitFork, Plus, Trash2, X } from "lucide-react";
import { SelectField } from "@/components/ui/select-field";
import { MultiSelectField } from "@/components/ui/multi-select-field";
import { type ConditionField, type FlowRule, conditionFieldLabels } from "@/lib/approval-flow";
import { type TreeCondition, conditionProblems } from "./builder-types";
import { CloseButton } from "./step-inspector";
import styles from "./builder.module.css";

export type ValueOption = { value: string; label: string; detail?: string };

type Props = {
  node: TreeCondition;
  options: Record<ConditionField, ValueOption[]>;
  readOnly: boolean;
  canMoveBack: boolean;
  canMoveForward: boolean;
  /** Steps inside the Yes and No branches; removing the condition removes them too. */
  branchSteps: number;
  onChange: (node: TreeCondition) => void;
  onMove: (direction: -1 | 1) => void;
  onRemove: () => void;
  onClose?: () => void;
};

const FIELDS = Object.keys(conditionFieldLabels) as ConditionField[];

/** A condition block: a name, one or more rules, and whether all or any must hold. */
export function ConditionInspector({ node, options, readOnly, canMoveBack, canMoveForward, branchSteps, onChange, onMove, onRemove, onClose }: Props) {
  const set = (patch: Partial<TreeCondition>) => onChange({ ...node, ...patch });
  const setRule = (index: number, rule: FlowRule) => set({ rules: node.rules.map((item, position) => position === index ? rule : item) });
  const problems = conditionProblems(node);
  return <div className={styles.inspector} aria-label="Condition settings">
    <header className={styles.inspectorHead}>
      <div><small><GitFork size={12} aria-hidden="true" /> Condition</small><h2>{node.name.trim() || "Untitled condition"}</h2></div>
      {readOnly ? null : <div className={styles.inspectorTools}>
        <button type="button" onClick={() => onMove(-1)} disabled={!canMoveBack} aria-label="Move condition up" title="Move up"><ArrowUp size={15} aria-hidden="true" /></button>
        <button type="button" onClick={() => onMove(1)} disabled={!canMoveForward} aria-label="Move condition down" title="Move down"><ArrowDown size={15} aria-hidden="true" /></button>
        <button type="button" data-tone="danger" onClick={onRemove} aria-label="Remove condition" title={branchSteps ? `Removes the condition and the ${branchSteps} step${branchSteps === 1 ? "" : "s"} in its branches` : "Remove condition"}><Trash2 size={15} aria-hidden="true" /></button>
        <CloseButton onClose={onClose} />
      </div>}
    </header>
    <fieldset className={styles.inspectorBody} disabled={readOnly}>
      <div className={styles.setting}>
        <label htmlFor="condition-name">Name</label>
        <input id="condition-name" value={node.name} maxLength={160} placeholder="e.g. Is it a Capex project?" onChange={(event) => set({ name: event.target.value })} />
      </div>
      <div className={styles.setting}>
        <span className={styles.settingLabel}>Yes when</span>
        <div className={styles.segmented} role="radiogroup" aria-label="How rules combine">
          <button type="button" role="radio" aria-checked={node.match === "all"} onClick={() => set({ match: "all" })}>All rules match</button>
          <button type="button" role="radio" aria-checked={node.match === "any"} onClick={() => set({ match: "any" })}>Any rule matches</button>
        </div>
      </div>
      <ol className={styles.ruleList}>
        {node.rules.map((rule, index) => <li key={index}>
          <div className={styles.ruleRow}><span>Rule {index + 1}</span>{node.rules.length > 1 && !readOnly ? <button type="button" aria-label={`Remove rule ${index + 1}`} onClick={() => set({ rules: node.rules.filter((_, position) => position !== index) })}><X size={13} aria-hidden="true" /></button> : null}</div>
          <SelectField id={`rule-${index}-field`} name={`rule_${index}_field`} label="Checks" value={rule.field} onChange={(value) => setRule(index, { ...rule, field: value as ConditionField, values: [] })} options={FIELDS.map((field) => ({ value: field, label: conditionFieldLabels[field] }))} />
          <SelectField id={`rule-${index}-operator`} name={`rule_${index}_operator`} label="Compare" value={rule.operator} onChange={(value) => setRule(index, { ...rule, operator: value as FlowRule["operator"] })} options={[{ value: "is_any_of", label: "is any of" }, { value: "is_none_of", label: "is none of" }]} />
          <MultiSelectField id={`rule-${index}-values`} label="Values" values={rule.values} options={options[rule.field].map((option) => ({ value: option.value, label: option.label, description: option.detail }))} onChange={(values) => setRule(index, { ...rule, values })} placeholder={`Choose ${conditionFieldLabels[rule.field].toLowerCase()}`} searchPlaceholder={`Search ${conditionFieldLabels[rule.field].toLowerCase()}`} disabled={readOnly} invalid={!readOnly && rule.values.length === 0} />
          {options[rule.field].length ? null : <p className={styles.hint}>No {conditionFieldLabels[rule.field].toLowerCase()} options are set up yet.</p>}
        </li>)}
      </ol>
      {readOnly || node.rules.length >= 10 ? null : <button type="button" className={styles.secondary} onClick={() => set({ rules: [...node.rules, { field: "impacts", operator: "is_any_of", values: [] }] })}><Plus size={15} aria-hidden="true" />Add rule</button>}
      <p className={styles.hint}>Ideas that match go down <strong>Yes</strong>, the rest down <strong>No</strong>. Both continue with the steps after this block. The route is fixed when the idea is submitted.</p>
      {problems.length ? <p className={styles.problem}>{problems[0]}</p> : null}
    </fieldset>
  </div>;
}
