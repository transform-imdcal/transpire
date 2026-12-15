"use client";

import { Pencil, Plus, Star, Trash2, Upload } from "lucide-react";
import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { SidePanel } from "@/components/admin/side-panel";
import { apiRequest } from "@/lib/api";
import register from "@/components/admin/admin-register.module.css";
import shared from "../admin.module.css";
import styles from "./directory.module.css";

export type DirectorySource = {
  id: string;
  name: string;
  slug: string;
  is_primary: boolean;
  allowed_email_domains: string[];
  max_drop_percent: number;
  retention_days: number;
  file_name_pattern: string;
  file_name_match: "pattern" | "exact";
  column_mapping: Record<string, string> | null;
  sftp_enabled: boolean;
  sftp_host: string;
  inbox_folder: string;
  inbox_waiting: string[];
  employees_active: number;
  employees_missing: number;
  employees_left: number;
  last_applied_at: string | null;
  last_run_status: string | null;
  colour: number;
};

export async function problem(response: Response, fallback: string) {
  const payload = await response.json().catch(() => null) as { detail?: string | Array<{ msg: string }> } | null;
  if (Array.isArray(payload?.detail)) return payload.detail[0]?.msg?.replace(/^Value error, /, "") ?? fallback;
  return payload?.detail ?? fallback;
}

type Done = (message: string) => Promise<void> | void;

/** Add a source, or change its name and file rules. Non-primary sources can be made primary or removed. */
export function SourceSettingsPanel({ source, open, onClose, onDone }: { source: DirectorySource | null; open: boolean; onClose: () => void; onDone: Done }) {
  const [name, setName] = useState("");
  const [domains, setDomains] = useState("");
  const [drop, setDrop] = useState(10);
  const [retention, setRetention] = useState(90);
  const [pattern, setPattern] = useState("");
  const [match, setMatch] = useState<"pattern" | "exact">("pattern");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    const timer = window.setTimeout(() => {
      setName(source?.name ?? ""); setDomains(source?.allowed_email_domains.join(", ") ?? "");
      setDrop(source?.max_drop_percent ?? 10); setRetention(source?.retention_days ?? 90); setPattern(source?.file_name_pattern ?? ""); setMatch(source?.file_name_match ?? "pattern"); setError("");
    }, 0);
    return () => window.clearTimeout(timer);
  }, [open, source]);

  const call = async (label: string, path: string, method: string, body?: object) => {
    setBusy(label); setError("");
    try {
      const response = await apiRequest(path, { method, body: body ? JSON.stringify(body) : undefined });
      if (!response.ok) { setError(await problem(response, "That could not be saved.")); return false; }
      return true;
    } catch {
      setError("The HR directory is temporarily unavailable.");
      return false;
    } finally { setBusy(""); }
  };

  const save = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const body = { name, allowed_email_domains: domains.split(/[\s,]+/).filter(Boolean), max_drop_percent: drop, retention_days: retention, file_name_pattern: pattern, file_name_match: match };
    const ok = await call("save", source ? `/admin/directory/sources/${source.id}` : "/admin/directory/sources", source ? "PUT" : "POST", body);
    if (ok) { onClose(); await onDone(source ? `${name} saved. The rules apply from its next file.` : `${name} added. Upload a file or set up its SFTP connection.`); }
  };

  return <SidePanel open={open} onClose={onClose} title={source ? `${source.name} settings` : "Add an HR source"} description={source ? undefined : "A separate HR file, for example from a subsidiary. Its people are checked against its own files only."}>
    <form className={shared.form} onSubmit={(event) => void save(event)}>
      <div className={shared.field}><label htmlFor="source-name">Name</label><input id="source-name" required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} placeholder="DU subsidiary" /><small className={styles.sub}>Shown as the person&apos;s organisation.</small></div>
      <div className={shared.field}><label htmlFor="source-domains">Company email domains</label><input id="source-domains" value={domains} onChange={(event) => setDomains(event.target.value)} placeholder="dishmangroup.com" /><small className={styles.sub}>Only these domains can be invited. Empty allows any domain.</small></div>
      <div className={shared.field}>
        <label htmlFor="source-pattern">Which files belong to this source</label>
        <div className={register.segmented} role="group" aria-label="Match files by">
          <button type="button" aria-pressed={match === "pattern"} onClick={() => setMatch("pattern")}>Pattern</button>
          <button type="button" aria-pressed={match === "exact"} onClick={() => setMatch("exact")}>Exact file name</button>
        </div>
        <input id="source-pattern" maxLength={120} value={pattern} onChange={(event) => setPattern(event.target.value)} placeholder={match === "pattern" ? "Dishman_HR_*" : "HR_Master.xlsx"} />
        <small className={styles.sub}>{match === "pattern" ? "* matches anything, ? one character." : "Only a file with exactly this name. The extension is optional."} Empty accepts any file.</small>
      </div>
      <div className={styles.twoEqual}>
        <div className={shared.field}><label htmlFor="source-drop">Block a file if more than this % disappear</label><input id="source-drop" type="number" min={1} max={100} value={drop} onChange={(event) => setDrop(Number(event.target.value))} /></div>
        <div className={shared.field}><label htmlFor="source-retention">Keep processed files for (days)</label><input id="source-retention" type="number" min={1} max={3650} value={retention} onChange={(event) => setRetention(Number(event.target.value))} /></div>
      </div>
      {error ? <p className={styles.blocked} role="alert">{error}</p> : null}
      <button type="submit" className={shared.primary} disabled={busy !== ""}>{busy === "save" ? "Saving" : source ? "Save" : "Add source"}</button>
      {source && !source.is_primary ? <div className={styles.cardActions}>
        <button type="button" className={styles.secondary} disabled={busy !== ""} onClick={() => void (async () => { if (await call("primary", `/admin/directory/sources/${source.id}/primary`, "POST")) { onClose(); await onDone(`${source.name} is now the primary source. It keeps an email when two sources report the same one.`); } })()}><Star size={15} aria-hidden="true" />Make primary</button>
        <button type="button" className={styles.danger} disabled={busy !== ""} onClick={() => void (async () => { if (await call("remove", `/admin/directory/sources/${source.id}`, "DELETE")) { onClose(); await onDone(`${source.name} removed.`); } })()}><Trash2 size={15} aria-hidden="true" />Remove source</button>
      </div> : null}
    </form>
  </SidePanel>;
}

type MappingField = { key: string; label: string; required: boolean };
type Preview = { headers: string[]; rows: number; suggested: Record<string, string>; current: Record<string, string> | null; fields: MappingField[] };

/** Which column of the source's file feeds each field. Saving pins the file's columns. */
export function MappingPanel({ source, onClose, onDone }: { source: DirectorySource | null; onClose: () => void; onDone: Done }) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => { setPreview(null); setMapping({}); setError(""); }, 0);
    return () => window.clearTimeout(timer);
  }, [source]);

  const read = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file || !source) return;
    setBusy("read"); setError("");
    try {
      const response = await apiRequest(`/admin/directory/sources/${source.id}/mapping/preview?file_name=${encodeURIComponent(file.name)}`, {
        method: "POST", body: await file.arrayBuffer(), headers: { "Content-Type": "application/octet-stream" },
      });
      if (!response.ok) { setError(await problem(response, "The file could not be read.")); return; }
      const result = await response.json() as Preview;
      const current = Object.fromEntries(Object.entries(result.current ?? {}).filter(([, header]) => result.headers.includes(header)));
      setPreview(result); setMapping({ ...result.suggested, ...current });
    } finally { setBusy(""); event.target.value = ""; }
  };

  const save = async () => {
    if (!source || !preview) return;
    setBusy("save"); setError("");
    try {
      const response = await apiRequest(`/admin/directory/sources/${source.id}/mapping`, {
        method: "PUT", body: JSON.stringify({ headers: preview.headers, mapping: Object.fromEntries(Object.entries(mapping).filter(([, header]) => header)) }),
      });
      if (!response.ok) { setError(await problem(response, "The mapping could not be saved.")); return; }
      onClose(); await onDone(`Columns saved for ${source.name}. Files with these columns are accepted from now on.`);
    } finally { setBusy(""); }
  };

  const mapped = source?.column_mapping ? Object.entries(source.column_mapping) : [];
  return <SidePanel open={Boolean(source)} onClose={onClose} title={source ? `Columns of ${source.name}` : "Columns"} description="A file whose columns differ from these is refused until the columns are saved again.">
    {source ? <div className={shared.form}>
      {!preview ? <>
        {mapped.length ? <dl className={styles.connection}>{mapped.map(([field, header]) => <div key={field}><dt>{field.replaceAll("_", " ")}</dt><dd><code>{header}</code></dd></div>)}</dl> : <p className={styles.sub}>Not set yet. The first applied file pins the usual column names automatically.</p>}
        <label className={styles.drop}><Upload size={18} aria-hidden="true" /><span>{busy === "read" ? "Reading" : "Choose a sample file to map its columns"}</span><input type="file" accept=".xlsx,.csv" onChange={(event) => void read(event)} /></label>
      </> : <>
        <p className={styles.sub}>{preview.headers.length} columns, {preview.rows} rows. Only Employee ID and Email are required; columns left empty are not read.</p>
        <div className={styles.mapping}>{preview.fields.map((field) => <label key={field.key} className={shared.field}>
          <span>{field.label}{field.required ? <b className={styles.required}> required</b> : null}</span>
          <select value={mapping[field.key] ?? ""} onChange={(event) => setMapping({ ...mapping, [field.key]: event.target.value })}>
            <option value="">Not in this file</option>
            {preview.headers.map((header) => <option key={header} value={header}>{header}</option>)}
          </select>
        </label>)}</div>
        <div className={styles.cardActions}>
          <button type="button" className={shared.primary} onClick={() => void save()} disabled={busy !== ""}>{busy === "save" ? "Saving" : "Save columns"}</button>
          <button type="button" className={styles.secondary} onClick={() => setPreview(null)}>Back</button>
        </div>
      </>}
      {error ? <p className={styles.blocked} role="alert">{error}</p> : null}
    </div> : null}
  </SidePanel>;
}

type Choices = { origin: "hr" | "admin"; choices: string[]; added: string[] };

/** A source's departments: from its HR file, or kept by administrators when the file has none. */
export function DepartmentsPanel({ source, onClose, onDone }: { source: DirectorySource | null; onClose: () => void; onDone: Done }) {
  const [choices, setChoices] = useState<Choices | null>(null);
  const [name, setName] = useState("");
  const [editing, setEditing] = useState<{ previous: string; name: string } | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!source) return;
    let live = true;
    const timer = window.setTimeout(async () => {
      setChoices(null); setError(""); setName(""); setEditing(null);
      const response = await apiRequest(`/admin/directory/sources/${source.id}/departments`).catch(() => null);
      if (live && response?.ok) setChoices(await response.json() as Choices);
    }, 0);
    return () => { live = false; window.clearTimeout(timer); };
  }, [source]);

  const call = async (label: string, method: string, body?: object, query = "") => {
    if (!source) return;
    setBusy(label); setError("");
    try {
      const response = await apiRequest(`/admin/directory/sources/${source.id}/departments${query}`, { method, body: body ? JSON.stringify(body) : undefined });
      if (!response.ok) { setError(await problem(response, "That could not be saved.")); return; }
      setChoices(await response.json() as Choices); setName(""); setEditing(null);
      await onDone("");
    } finally { setBusy(""); }
  };

  return <SidePanel open={Boolean(source)} onClose={onClose} title={source ? `Departments of ${source.name}` : "Departments"} description={choices?.origin === "hr" ? "From this source's HR file. Employees can only be moved between these." : "This source's HR file has no departments, so administrators keep the list."}>
    {source && choices ? <div className={shared.form}>
      {choices.origin === "hr"
        ? <ul className={styles.plainList}>{choices.choices.map((item) => <li key={item}>{item}</li>)}</ul>
        : <>
          {choices.added.length ? <ul className={styles.plainList}>{choices.added.map((item) => <li key={item}>
            {editing?.previous === item
              ? <form className={styles.inlineForm} onSubmit={(event) => { event.preventDefault(); void call("rename", "PATCH", editing); }}><input aria-label={`New name for ${item}`} value={editing.name} onChange={(event) => setEditing({ ...editing, name: event.target.value })} autoFocus /><button type="submit" className={styles.secondary} disabled={busy !== ""}>Save</button><button type="button" className={styles.secondary} onClick={() => setEditing(null)}>Cancel</button></form>
              : <><span>{item}</span><span className={styles.rowActions}><button type="button" className={styles.iconButton} aria-label={`Rename ${item}`} onClick={() => setEditing({ previous: item, name: item })}><Pencil size={14} aria-hidden="true" /></button><button type="button" className={styles.iconButton} aria-label={`Remove ${item}`} disabled={busy !== ""} onClick={() => void call("remove", "DELETE", undefined, `?name=${encodeURIComponent(item)}`)}><Trash2 size={14} aria-hidden="true" /></button></span></>}
          </li>)}</ul> : <p className={styles.sub}>No departments yet.</p>}
          <form className={styles.inlineForm} onSubmit={(event) => { event.preventDefault(); if (name.trim()) void call("add", "POST", { name }); }}>
            <input aria-label="New department" value={name} onChange={(event) => setName(event.target.value)} placeholder="Department name" maxLength={200} />
            <button type="submit" className={styles.secondary} disabled={busy !== "" || !name.trim()}><Plus size={15} aria-hidden="true" />Add</button>
          </form>
        </>}
      {error ? <p className={styles.blocked} role="alert">{error}</p> : null}
    </div> : source ? <p>Loading departments</p> : null}
  </SidePanel>;
}
