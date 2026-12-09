"use client";

import { Building2 } from "lucide-react";
import { useEffect, useState } from "react";
import { SidePanel } from "@/components/admin/side-panel";
import { SelectField } from "@/components/ui/select-field";
import { apiRequest } from "@/lib/api";
import shared from "@/app/admin/admin.module.css";

export type DepartmentTarget = {
  employeeId: string;
  name: string;
  department: string;
  hrDepartment: string;
  edited: boolean;
  organisation?: string;
};

type Choices = { origin: "hr" | "admin"; choices: string[]; added: string[] };

const HR_VALUE = "__hr__";

async function problem(response: Response, fallback: string) {
  const payload = await response.json().catch(() => null) as { detail?: string } | null;
  return typeof payload?.detail === "string" ? payload.detail : fallback;
}

/**
 * Change one employee's department. Only the departments of their own HR source can be
 * chosen; a later HR file with a different department replaces the edit.
 */
export function DepartmentEditor({ target, onClose, onSaved }: { target: DepartmentTarget | null; onClose: () => void; onSaved: (message: string) => void }) {
  const [choices, setChoices] = useState<Choices | null>(null);
  const [value, setValue] = useState(HR_VALUE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!target) return;
    let live = true;
    const timer = window.setTimeout(async () => {
      setChoices(null); setError("");
      setValue(target.edited ? target.department : HR_VALUE);
      const response = await apiRequest(`/admin/directory/employees/${encodeURIComponent(target.employeeId)}/departments`).catch(() => null);
      if (!live) return;
      if (response?.ok) setChoices(await response.json() as Choices);
      else setError("The departments could not be loaded.");
    }, 0);
    return () => { live = false; window.clearTimeout(timer); };
  }, [target]);

  const save = async () => {
    if (!target) return;
    setBusy(true); setError("");
    try {
      const response = await apiRequest(`/admin/directory/employees/${encodeURIComponent(target.employeeId)}/department`, {
        method: "PUT",
        body: JSON.stringify({ department: value === HR_VALUE ? null : value }),
      });
      if (!response.ok) { setError(await problem(response, "The department could not be saved.")); return; }
      const saved = await response.json() as { department: string; department_edited: boolean };
      onSaved(saved.department_edited ? `${target.name} is now in ${saved.department}.` : `${target.name} is back on the HR department${saved.department ? ` (${saved.department})` : ""}.`);
      onClose();
    } catch {
      setError("Saving is temporarily unavailable.");
    } finally { setBusy(false); }
  };

  const options = choices ? [
    { value: HR_VALUE, label: target?.hrDepartment ? `HR department: ${target.hrDepartment}` : "No department (as in the HR file)" },
    ...choices.choices.filter((item) => item !== target?.hrDepartment).map((item) => ({ value: item, label: item })),
  ] : [];

  return <SidePanel open={Boolean(target)} onClose={onClose} title={target ? `Department of ${target.name}` : "Department"} description={target?.organisation ? `Choices come from ${target.organisation}'s HR file.` : undefined}>
    {target ? <div className={shared.form}>
      {!choices && !error ? <p>Loading departments</p> : null}
      {choices && !choices.choices.length ? <p><Building2 size={15} aria-hidden="true" /> {target.organisation ?? "This source"} has no departments yet. Add them under HR directory → the source&apos;s Departments.</p> : null}
      {choices && choices.choices.length ? <SelectField id="employee-department" name="department" label="Department" value={value} onChange={setValue} disabled={busy} options={options} /> : null}
      {choices ? <small>{choices.origin === "hr" ? "If a later HR file gives a different department, HR's value replaces this edit." : "Departments added by administrators, because this source's HR file has none."}</small> : null}
      {error ? <p role="alert">{error}</p> : null}
      <button type="button" className={shared.primary} onClick={() => void save()} disabled={busy || !choices || !choices.choices.length}>{busy ? "Saving" : "Save department"}</button>
    </div> : null}
  </SidePanel>;
}
