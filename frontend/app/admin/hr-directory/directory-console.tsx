"use client";

import { AlertTriangle, Building2, CheckCircle2, CircleSlash, Columns3, Copy, FileUp, Hourglass, Pencil, Plus, Search, Settings2, Star, Upload } from "lucide-react";
import { ChangeEvent, useCallback, useEffect, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { DepartmentEditor, type DepartmentTarget } from "@/components/admin/department-editor";
import { SidePanel } from "@/components/admin/side-panel";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { StatusPill } from "@/components/ui/workspace";
import register from "@/components/admin/admin-register.module.css";
import { apiRequest } from "@/lib/api";
import { useAdminSession } from "@/lib/use-admin-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import shared from "../admin.module.css";
import { isWorkspaceOwner } from "@/lib/roles";
import styles from "./directory.module.css";
import { SftpCard } from "./sftp-card";
import { OrganisationDot, OrganisationTag } from "@/components/admin/organisation-tag";
import { DepartmentsPanel, type DirectorySource, MappingPanel, problem, SourceSettingsPanel } from "./source-panels";

type Unresolved = { employee_id: string; name: string; roles: string[]; employees: number };
type Overview = { sources: DirectorySource[]; employees_active: number; employees_missing: number; employees_left: number; employees_with_account: number; employees_awaiting: number; last_applied_at: string | null; unresolved: Unresolved[] };
type Person = { employee_id: string; name: string; reason?: string; fields?: string[] };
type Run = { id: string; source_id: string; file_name: string; source: string; status: "previewed" | "applied" | "rejected" | "duplicate" | "failed"; created_at: string; summary: Record<string, number | null>; report: { message?: string; columns_changed?: boolean; name_warning?: string; skipped_files?: string[]; issues?: { line: number; employee_id: string | null; severity: string; message: string }[]; new?: Person[]; changed?: Person[]; missing?: Person[]; leaving?: Person[]; awaiting?: Person[]; invited?: Person[]; deactivated?: Person[]; review?: Person[]; email_changes?: { name: string; from: string; to: string }[]; department_replaced?: { employee_id: string; name: string; from: string; to: string }[]; department_review?: { employee_id: string; name: string; department: string }[]; unresolved?: Unresolved[]; reroutes?: string[] } };
type Employee = { employee_id: string; display_name: string; email: string | null; location: string; department: string; hr_department: string; department_edited: boolean; sub_department: string; source_id: string; organisation: string; manager_name: string | null; hod_name: string | null; status: string; has_account: boolean; access_review: "pending" | "approved" | "excluded" };

const dateTime = new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

function RunStatus({ status }: { status: Run["status"] }) {
  if (status === "applied") return <StatusPill tone="success" icon={<CheckCircle2 size={14} aria-hidden="true" />}>Applied</StatusPill>;
  if (status === "previewed") return <StatusPill tone="info">Preview</StatusPill>;
  if (status === "duplicate") return <StatusPill icon={<Copy size={14} aria-hidden="true" />}>Already applied</StatusPill>;
  return <StatusPill tone="danger" icon={<AlertTriangle size={14} aria-hidden="true" />}>{status === "rejected" ? "Rejected" : "Failed"}</StatusPill>;
}

export function DirectoryConsole() {
  const router = useRouter();
  const { session, loading } = useAdminSession();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [employees, setEmployees] = useState<Employee[]>([]);
  const [query, setQuery] = useState("");
  const [organisation, setOrganisation] = useState("all");
  const [sourceId, setSourceId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Run | null>(null);
  const [openRun, setOpenRun] = useState<Run | null>(null);
  const [settingsFor, setSettingsFor] = useState<DirectorySource | "new" | null>(null);
  const [mappingFor, setMappingFor] = useState<DirectorySource | null>(null);
  const [departmentsFor, setDepartmentsFor] = useState<DirectorySource | null>(null);
  const [departmentTarget, setDepartmentTarget] = useState<DepartmentTarget | null>(null);
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const overviewResponse = await apiRequest("/admin/directory");
      if (overviewResponse.status === 403) return router.replace("/home");
      if (!overviewResponse.ok) return;
      const next = await overviewResponse.json() as Overview;
      setOverview(next);
      setSourceId((current) => next.sources.some((item) => item.id === current) ? current : next.sources[0]?.id ?? "");
    } catch {
      setError("The HR directory could not be loaded.");
    }
  }, [router]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  const loadRuns = useCallback(async () => {
    if (!sourceId) return;
    const response = await apiRequest(`/admin/directory/runs?source_id=${encodeURIComponent(sourceId)}`).catch(() => null);
    if (response?.ok) setRuns(await response.json() as Run[]);
  }, [sourceId]);

  useEffect(() => {
    const timer = window.setTimeout(() => void loadRuns(), 0);
    return () => window.clearTimeout(timer);
  }, [loadRuns, overview]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(async () => {
      const scope = organisation === "all" ? "" : `&source_id=${encodeURIComponent(organisation)}`;
      const response = await apiRequest(`/admin/directory/employees?limit=500&query=${encodeURIComponent(query)}${scope}`).catch(() => null);
      if (response?.ok) setEmployees(await response.json() as Employee[]);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query, organisation, session, overview]);

  const done = async (text: string) => {
    if (text) { setMessage(text); setError(""); }
    await load();
  };

  const send = async (mode: "preview" | "apply", force = false) => {
    if (!file) return;
    setBusy(mode); setError(""); setMessage("");
    try {
      const response = await apiRequest(`/admin/directory/upload?file_name=${encodeURIComponent(file.name)}&mode=${mode}&force=${force}&source_id=${encodeURIComponent(sourceId)}`, {
        method: "POST",
        body: await file.arrayBuffer(),
        headers: { "Content-Type": "application/octet-stream" },
      });
      if (!response.ok) { setError(await problem(response, "The file could not be processed.")); return; }
      const run = await response.json() as Run;
      if (mode === "preview" || run.status !== "applied") setPreview(run);
      if (run.status === "applied") {
        setMessage(`${file.name} applied: ${run.summary.new ?? 0} new, ${run.summary.changed ?? 0} changed, ${run.summary.deactivated ?? 0} deactivated.${run.summary.awaiting_verification ? ` ${run.summary.awaiting_verification} awaiting verification in People; nobody was invited.` : ""}`);
        setPreview(null); setFile(null);
      } else if (run.status === "duplicate") {
        setMessage("This exact file was already applied. Nothing changed.");
        setPreview(null);
      }
      await load();
    } catch {
      setError("Uploading is temporarily unavailable.");
    } finally { setBusy(""); }
  };

  const processInbox = async () => {
    setBusy("inbox"); setError(""); setMessage("");
    try {
      const response = await apiRequest(`/admin/directory/inbox/process?source_id=${encodeURIComponent(sourceId)}`, { method: "POST" });
      if (!response.ok) { setError("The inbox could not be processed."); return; }
      const processed = await response.json() as Run[];
      setMessage(processed.length ? `Processed ${processed.length} file${processed.length === 1 ? "" : "s"} from the inbox.` : "No settled files in the inbox. Files are picked up a minute after they finish arriving.");
      await load();
    } catch {
      setError("The inbox is temporarily unavailable.");
    } finally { setBusy(""); }
  };

  if (loading || !session) return <main className={shared.loading}>Loading administration</main>;
  const colourOf = new Map((overview?.sources ?? []).map((item) => [item.id, item.colour]));
  const source = overview?.sources.find((item) => item.id === sourceId) ?? overview?.sources[0] ?? null;

  return (
    <AdminShell
      session={session}
      active="hr_directory"
      eyebrow="Access"
      title="HR directory"
      description="Employees as reported by each HR source. Reporting managers and heads of department from here drive dynamic approval steps."
      actions={<button type="button" className={styles.secondary} onClick={() => setSettingsFor("new")}><Plus size={16} aria-hidden="true" />Add source</button>}
    >
      {message || error ? <div className={shared.notices}>
        {message ? <DismissibleNotice onDismiss={() => setMessage("")}>{message}</DismissibleNotice> : null}
        {error ? <DismissibleNotice tone="error" onDismiss={() => setError("")}>{error}</DismissibleNotice> : null}
      </div> : null}

      {overview ? <dl className={styles.stats}>
        <div><dt>Active employees</dt><dd>{overview.employees_active}</dd></div>
        <div><dt>Awaiting verification</dt><dd>{overview.employees_awaiting}{overview.employees_awaiting ? <button type="button" className={styles.inlineLink} onClick={() => router.push("/admin/people?status=awaiting")}>Review in People</button> : null}</dd></div>
        <div><dt>With a TRANSPIRE account</dt><dd>{overview.employees_with_account}</dd></div>
        <div><dt>Missing from last file</dt><dd>{overview.employees_missing}</dd></div>
        <div><dt>Left</dt><dd>{overview.employees_left}</dd></div>
        <div><dt>Last applied</dt><dd className={styles.small}>{overview.last_applied_at ? dateTime.format(new Date(overview.last_applied_at)) : "Never"}</dd></div>
      </dl> : null}

      {source ? <section className={styles.sourceBar} aria-label="HR sources">
        <div className={register.segmented} role="group" aria-label="HR source">
          {overview?.sources.map((item) => <button key={item.id} type="button" aria-pressed={item.id === source.id} onClick={() => { setSourceId(item.id); setPreview(null); setFile(null); }}>
            <OrganisationDot colour={item.colour} />{item.name}{item.is_primary ? <Star size={13} aria-label="Primary" /> : null}<span>{item.employees_active}</span>
          </button>)}
        </div>
        <div className={styles.cardActions}>
          <button type="button" className={styles.secondary} onClick={() => setMappingFor(source)}><Columns3 size={15} aria-hidden="true" />Columns</button>
          <button type="button" className={styles.secondary} onClick={() => setDepartmentsFor(source)}><Building2 size={15} aria-hidden="true" />Departments</button>
          <button type="button" className={styles.secondary} onClick={() => setSettingsFor(source)}><Settings2 size={15} aria-hidden="true" />Settings</button>
        </div>
      </section> : null}

      {source ? <div className={styles.sources}>
        <SftpCard key={source.id} sourceId={source.id} isOwner={isWorkspaceOwner(session.roles)} onRun={load} />
        <section className={styles.card} aria-labelledby="upload-title">
          <h2 id="upload-title"><FileUp size={17} aria-hidden="true" />Upload a file to {source.name}</h2>
          <p className={styles.small}>{source.employees_active} active · {source.employees_missing} missing once · {source.employees_left} left{source.allowed_email_domains.length ? ` · invites only ${source.allowed_email_domains.join(", ")}` : ""}</p>
          <p className={styles.small}>Inbox folder <code>{source.inbox_folder}</code>{source.inbox_waiting.length ? ` · waiting: ${source.inbox_waiting.join(", ")}` : ""} <button type="button" className={styles.inlineLink} onClick={() => void processInbox()} disabled={busy !== ""}>{busy === "inbox" ? "Checking" : "Check inbox now"}</button></p>
          <label className={styles.drop}>
            <Upload size={18} aria-hidden="true" />
            <span>{file ? file.name : "Choose the HR report (.xlsx or .csv)"}</span>
            <input type="file" accept=".xlsx,.csv" onChange={(event: ChangeEvent<HTMLInputElement>) => { setFile(event.target.files?.[0] ?? null); setPreview(null); }} />
          </label>
          <button type="button" className={shared.primary} disabled={!file || busy !== ""} onClick={() => void send("preview")}>{busy === "preview" ? "Checking" : "Preview changes"}</button>
        </section>
      </div> : null}

      {overview?.unresolved.length ? <section className={`${register.surface} ${styles.unresolved}`} aria-labelledby="unresolved-title">
        <div className={register.toolbar}><h2 id="unresolved-title" className={styles.sectionTitle}><AlertTriangle size={16} aria-hidden="true" />Managers in no HR source <span className={styles.count}>{overview.unresolved.length}</span></h2></div>
        <p className={styles.sub}>Employees point to these IDs, but no source contains them, so their approval steps are skipped. Check the subsidiary file or the ID.</p>
        <div className={shared.tableWrap}><table className={register.table}>
          <thead><tr><th>ID</th><th>Name in the HR file</th><th>Role</th><th>Employees</th></tr></thead>
          <tbody>{overview.unresolved.map((item) => <tr key={item.employee_id}><td><code>{item.employee_id}</code></td><td>{item.name || "—"}</td><td>{item.roles.join(", ")}</td><td>{item.employees}</td></tr>)}</tbody>
        </table></div>
      </section> : null}

      {preview ? <section className={styles.previewCard} aria-labelledby="preview-title" data-status={preview.status}>
        <header><h2 id="preview-title">{preview.status === "previewed" ? `What ${preview.file_name} will change` : `${preview.file_name} was not applied`}</h2><RunStatus status={preview.status} /></header>
        {preview.report.message ? <p className={styles.blocked}><AlertTriangle size={16} aria-hidden="true" />{preview.report.message}</p> : null}
        {preview.report.columns_changed && source ? <button type="button" className={styles.secondary} onClick={() => setMappingFor(source)}><Columns3 size={15} aria-hidden="true" />Review columns</button> : null}
        <RunReport run={preview} />
        <div className={styles.previewActions}>
          {preview.status === "previewed" ? <button type="button" className={shared.primary} onClick={() => void send("apply")} disabled={busy !== ""}>{busy === "apply" ? "Applying" : "Apply these changes"}</button> : null}
          {preview.status === "rejected" && preview.summary.rows ? <button type="button" className={styles.danger} onClick={() => void send("apply", true)} disabled={busy !== ""}>Apply anyway</button> : null}
          <button type="button" className={styles.secondary} onClick={() => { setPreview(null); setFile(null); }}>Cancel</button>
        </div>
      </section> : null}

      <section className={register.surface} aria-labelledby="runs-title">
        <div className={register.toolbar}><h2 id="runs-title" className={styles.sectionTitle}>Recent files{source ? ` · ${source.name}` : ""}</h2></div>
        {runs.length ? <div className={shared.tableWrap}><table className={register.table}>
          <thead><tr><th>File</th><th>Source</th><th>Result</th><th>Changes</th><th>When</th><th><span className={styles.srOnly}>Details</span></th></tr></thead>
          <tbody>{runs.map((run) => <tr key={run.id}>
            <td><strong>{run.file_name}</strong></td>
            <td>{run.source === "sftp" ? "SFTP" : run.source === "inbox" ? "Inbox folder" : "Upload"}</td>
            <td><RunStatus status={run.status} /></td>
            <td className={styles.changes}>{run.status === "applied" || run.status === "previewed" ? `${run.summary.new ?? 0} new · ${run.summary.changed ?? 0} changed · ${run.summary.leaving ?? 0} left${run.summary.rerouted ? ` · ${run.summary.rerouted} re-routed` : ""}` : run.report.message ?? ""}</td>
            <td>{dateTime.format(new Date(run.created_at))}</td>
            <td><div className={register.actions}><button type="button" onClick={() => setOpenRun(run)}>Details</button></div></td>
          </tr>)}</tbody>
        </table></div> : <p className={styles.empty}>No HR files have been processed yet.</p>}
      </section>

      <section className={`${register.surface} ${styles.employees}`} aria-labelledby="employees-title">
        <div className={register.toolbar}>
          <h2 id="employees-title" className={styles.sectionTitle}>Employees</h2>
          <div className={styles.cardActions}>
            {overview && overview.sources.length > 1 ? <label className={styles.searchBox}><Building2 size={15} aria-hidden="true" /><span className={styles.srOnly}>Organisation</span><select value={organisation} onChange={(event) => setOrganisation(event.target.value)}><option value="all">All organisations</option>{overview.sources.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label> : null}
            <label className={styles.searchBox}><Search size={15} aria-hidden="true" /><span className={styles.srOnly}>Search employees</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Name, ID, email or department" /></label>
          </div>
        </div>
        {employees.length ? <div className={shared.tableWrap}><table className={register.table}>
          <thead><tr><th>Employee</th><th>Organisation</th><th>Department</th><th>Reporting manager</th><th>Functional head (HoD)</th><th>Status</th></tr></thead>
          <tbody>{employees.map((employee) => <tr key={employee.employee_id} data-inactive={employee.status !== "active"}>
            <td><strong>{employee.display_name}</strong><small className={styles.sub}>{employee.employee_id}{employee.email ? ` · ${employee.email}` : " · no email"}</small></td>
            <td><OrganisationTag name={employee.organisation} colour={colourOf.get(employee.source_id)} /></td>
            <td><span className={styles.departmentCell}>{employee.department || "—"}{employee.department_edited ? <span className={styles.editedTag} title={`HR: ${employee.hr_department || "none"}`}>Edited</span> : null}<button type="button" className={styles.iconButton} aria-label={`Change ${employee.display_name}'s department`} onClick={() => setDepartmentTarget({ employeeId: employee.employee_id, name: employee.display_name, department: employee.department, hrDepartment: employee.hr_department, edited: employee.department_edited, organisation: employee.organisation })}><Pencil size={13} aria-hidden="true" /></button></span><small className={styles.sub}>{[employee.location, employee.sub_department].filter(Boolean).join(" · ")}</small></td>
            <td>{employee.manager_name ?? "—"}</td>
            <td>{employee.hod_name ?? "—"}</td>
            <td><div className={styles.statusCell}>{employee.status === "active" ? <StatusPill tone="success">Active</StatusPill> : employee.status === "missing" ? <StatusPill tone="warning">Missing once</StatusPill> : <StatusPill icon={<CircleSlash size={14} aria-hidden="true" />}>Left</StatusPill>}{employee.has_account ? <StatusPill tone="info">Has account</StatusPill> : employee.status === "left" ? null : employee.access_review === "excluded" ? <StatusPill>Not invited</StatusPill> : <StatusPill tone="warning" icon={<Hourglass size={14} aria-hidden="true" />}>Awaiting verification</StatusPill>}</div></td>
          </tr>)}</tbody>
        </table></div> : <p className={styles.empty}>{query ? "No employees match this search." : "The directory is empty until the first HR file is applied."}</p>}
      </section>

      <SidePanel open={Boolean(openRun)} onClose={() => setOpenRun(null)} title={openRun?.file_name ?? "Run"} description={openRun ? `${openRun.source === "sftp" ? "SFTP" : openRun.source === "inbox" ? "Inbox folder" : "Upload"} · ${dateTime.format(new Date(openRun.created_at))}` : undefined}>
        {openRun ? <div className={styles.runDetail}><RunStatus status={openRun.status} />{openRun.report.message ? <p className={styles.blocked}>{openRun.report.message}</p> : null}<RunReport run={openRun} /></div> : null}
      </SidePanel>

      <SourceSettingsPanel open={Boolean(settingsFor)} source={settingsFor === "new" ? null : settingsFor} onClose={() => setSettingsFor(null)} onDone={done} />
      <MappingPanel source={mappingFor} onClose={() => setMappingFor(null)} onDone={done} />
      <DepartmentsPanel source={departmentsFor} onClose={() => setDepartmentsFor(null)} onDone={done} />
      <DepartmentEditor target={departmentTarget} onClose={() => setDepartmentTarget(null)} onSaved={(text) => void done(text)} />
    </AdminShell>
  );
}

function PeopleList({ title, people, detail }: { title: string; people?: Person[]; detail?: (person: Person) => string | undefined }) {
  if (!people?.length) return null;
  return <details className={styles.group} open={people.length <= 8}>
    <summary>{title} <span>{people.length}</span></summary>
    <ul>{people.map((person) => <li key={`${title}-${person.employee_id}`}><strong>{person.name}</strong><small>{person.employee_id}{detail?.(person) ? ` · ${detail(person)}` : ""}</small></li>)}</ul>
  </details>;
}

function RunReport({ run }: { run: Run }) {
  const report = run.report;
  const nothing = !report.new?.length && !report.changed?.length && !report.missing?.length && !report.leaving?.length && !report.issues?.length && !report.invited?.length && !report.awaiting?.length && !report.reroutes?.length && !report.review?.length && !report.department_replaced?.length;
  return <div className={styles.report}>
    {report.name_warning ? <p className={styles.blocked} role="alert">{report.name_warning}</p> : null}
    {report.skipped_files?.length ? <details className={styles.group} open><summary>Older files skipped (only the newest is applied) <span>{report.skipped_files.length}</span></summary><ul>{report.skipped_files.map((name) => <li key={name}><small>{name}</small></li>)}</ul></details> : null}
    {run.summary.rows !== undefined ? <p className={styles.counts}>{run.summary.rows} rows · {run.summary.unchanged ?? 0} unchanged · {run.summary.new ?? 0} new · {run.summary.changed ?? 0} changed · {run.summary.returning ?? 0} returning · {run.summary.missing ?? 0} missing · {run.summary.leaving ?? 0} leaving</p> : null}
    <PeopleList title="New employees" people={report.new} />
    <PeopleList title="Changed" people={report.changed} detail={(person) => person.fields?.join(", ")} />
    <PeopleList title="Missing for the first time (no action yet)" people={report.missing} />
    <PeopleList title="Left: access removed" people={report.leaving} />
    <PeopleList title="Awaiting verification (not invited)" people={report.awaiting} detail={(person) => person.reason === "approver" ? "approver" : undefined} />
    <PeopleList title="Invited" people={report.invited} detail={(person) => person.reason === "approver" ? "approver" : undefined} />
    <PeopleList title="Deactivated" people={report.deactivated} />
    <PeopleList title="Needs your review" people={report.review} detail={(person) => person.reason} />
    {report.email_changes?.length ? <details className={styles.group} open><summary>Email changed for an existing account <span>{report.email_changes.length}</span></summary><ul>{report.email_changes.map((change) => <li key={change.name}><strong>{change.name}</strong><small>{change.from} → {change.to}. The account keeps signing in with the old address.</small></li>)}</ul></details> : null}
    {report.department_replaced?.length ? <details className={styles.group} open><summary>Department edits replaced by HR <span>{report.department_replaced.length}</span></summary><ul>{report.department_replaced.map((item) => <li key={item.employee_id}><strong>{item.name}</strong><small>{item.employee_id} · {item.from} → {item.to}</small></li>)}</ul></details> : null}
    {report.department_review?.length ? <details className={styles.group} open><summary>Edited department no longer in this source <span>{report.department_review.length}</span></summary><ul>{report.department_review.map((item) => <li key={item.employee_id}><strong>{item.name}</strong><small>{item.employee_id} · {item.department}. Choose another department.</small></li>)}</ul></details> : null}
    {report.unresolved?.length ? <details className={styles.group}><summary>Managers in no HR source <span>{report.unresolved.length}</span></summary><ul>{report.unresolved.map((item) => <li key={item.employee_id}><strong>{item.employee_id}{item.name ? ` · ${item.name}` : ""}</strong><small>{item.roles.join(", ")} of {item.employees} employee(s)</small></li>)}</ul></details> : null}
    {report.reroutes?.length ? <details className={styles.group} open><summary>Approvals re-routed <span>{report.reroutes.length}</span></summary><ul>{report.reroutes.map((note) => <li key={note}><small>{note}</small></li>)}</ul></details> : null}
    {report.issues?.length ? <details className={styles.group}><summary>Rows with issues <span>{report.issues.length}</span></summary><ul>{report.issues.map((issue, index) => <li key={`${issue.line}-${index}`} data-severity={issue.severity}><strong>Row {issue.line}{issue.employee_id ? ` · ${issue.employee_id}` : ""}</strong><small>{issue.message}</small></li>)}</ul></details> : null}
    {nothing && run.status === "previewed" ? <p className={styles.counts}>Nothing would change.</p> : null}
  </div>;
}
