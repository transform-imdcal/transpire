"use client";

import { AlertTriangle, CheckCircle2, ExternalLink, RefreshCw, Upload } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { DismissibleNotice } from "@/components/ui/dismissible-notice";
import { SectionCard, StatusPill } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { guideBySlug } from "@/lib/learn/guides";
import { sendUpload, type UploadForm } from "@/lib/upload";
import { useAdminSession } from "@/lib/use-admin-session";
import styles from "../admin.module.css";
import own from "./learning-media.module.css";

type MediaFile = { file: string; label: string; content_type: string; max_bytes: number; size_bytes: number | null; uploaded_at: string | null };
type MediaList = { storage: "s3" | "local"; guides: Array<{ slug: string; files: MediaFile[] }> };
type Notice = { tone: "success" | "error"; text: string };

const extension: Record<string, string> = { "video/mp4": ".mp4", "image/jpeg": ".jpg,.jpeg" };
const megabytes = (bytes: number) => `${(bytes / 1024 / 1024).toFixed(1)} MB`;
const when = (value: string) => new Intl.DateTimeFormat("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(value));

/** Platform administrators replace Learning Center videos here; files go straight to the bucket. */
export function LearningMediaConsole() {
  const { session, loading } = useAdminSession("platform");
  const [media, setMedia] = useState<MediaList | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<Notice | null>(null);
  const [progress, setProgress] = useState<Record<string, number>>({});

  const load = useCallback(async () => {
    setError("");
    try {
      const response = await apiRequest("/platform/learning-media");
      if (!response.ok) throw new Error(((await response.json().catch(() => ({}))) as { detail?: string }).detail);
      setMedia(await response.json() as MediaList);
    } catch (problem) {
      setError((problem as Error).message || "Learning media couldn't be loaded. Retry in a moment.");
    }
  }, []);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  const upload = async (guide: string, item: MediaFile, file: File) => {
    const id = `${guide}/${item.file}`;
    const allowed = extension[item.content_type].split(",");
    if (!allowed.some((ext) => file.name.toLowerCase().endsWith(ext))) {
      setNotice({ tone: "error", text: `${item.label} must be a ${allowed[0].slice(1).toUpperCase()} file.` });
      return;
    }
    if (file.size > item.max_bytes) {
      setNotice({ tone: "error", text: `${item.label} can be at most ${megabytes(item.max_bytes)}. This file is ${megabytes(file.size)}.` });
      return;
    }
    setNotice(null);
    setProgress((current) => ({ ...current, [id]: 0 }));
    const base = `/platform/learning-media/${guide}/${item.file}`;
    try {
      const started = await apiRequest(`${base}/upload`, { method: "POST", body: JSON.stringify({ size_bytes: file.size }) });
      const body = await started.json().catch(() => ({}));
      if (!started.ok) throw new Error((body as { detail?: string }).detail || "The upload couldn't start.");
      await sendUpload(file, body as UploadForm, (fraction) => setProgress((current) => ({ ...current, [id]: fraction })));
      const finished = await apiRequest(`${base}/complete`, { method: "POST" });
      const record = await finished.json().catch(() => ({}));
      if (!finished.ok) throw new Error((record as { detail?: string }).detail || "The upload couldn't be checked.");
      setMedia((current) => current && { ...current, guides: current.guides.map((entry) => entry.slug !== guide ? entry : { ...entry, files: entry.files.map((existing) => existing.file === item.file ? record as MediaFile : existing) }) });
      setNotice({ tone: "success", text: `${item.label} uploaded. Viewers get it the next time they open the guide.` });
    } catch (problem) {
      setNotice({ tone: "error", text: (problem as Error).message });
    } finally {
      setProgress((current) => { const next = { ...current }; delete next[id]; return next; });
    }
  };

  if (loading || !session) return <main className={styles.loading}>Opening Learning media</main>;

  return <AdminShell
    session={session}
    active="learning_media"
    title="Learning media"
    actions={media?.storage === "local" ? <StatusPill tone="warning" icon={<AlertTriangle size={14} aria-hidden="true" />}>Development storage</StatusPill> : undefined}
  >
    {notice ? <DismissibleNotice tone={notice.tone} onDismiss={() => setNotice(null)}>{notice.text}</DismissibleNotice> : null}
    {error ? <div className={own.error} role="alert"><p>{error}</p><button type="button" onClick={() => void load()}><RefreshCw size={15} aria-hidden="true" />Retry</button></div> : null}
    {media ? media.guides.map((guide) => {
      const page = guideBySlug(guide.slug);
      return <SectionCard
        key={guide.slug}
        title={page?.title ?? guide.slug}
        meta={`${guide.files.filter((item) => item.size_bytes !== null).length} of ${guide.files.length} uploaded`}
        actions={page ? <Link className={own.open} href={`/learn/${guide.slug}`}>Open guide<ExternalLink size={14} aria-hidden="true" /></Link> : undefined}
        flush
      >
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead><tr><th>File</th><th>Status</th><th>Limit</th><th aria-label="Actions" /></tr></thead>
            <tbody>{guide.files.map((item) => {
              const id = `${guide.slug}/${item.file}`;
              const sending = progress[id];
              const inputId = `upload-${guide.slug}-${item.file}`.replaceAll(".", "-");
              return <tr key={item.file}>
                <td><strong>{item.label}</strong><small className={own.file}>{item.file}</small></td>
                <td>{sending !== undefined
                  ? <span className={own.progress} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(sending * 100)} aria-label={`Uploading ${item.label}`}><i style={{ transform: `scaleX(${sending})` }} /><span>{Math.round(sending * 100)}%</span></span>
                  : item.size_bytes !== null && item.uploaded_at
                    ? <><StatusPill tone="success" icon={<CheckCircle2 size={14} aria-hidden="true" />}>Uploaded</StatusPill><small className={own.file}>{megabytes(item.size_bytes)} · {when(item.uploaded_at)}</small></>
                    : <StatusPill tone="warning" icon={<AlertTriangle size={14} aria-hidden="true" />}>Not uploaded</StatusPill>}</td>
                <td className={own.limit}>{megabytes(item.max_bytes)}</td>
                <td className={own.action}>
                  <input id={inputId} className={own.input} type="file" accept={`${item.content_type},${extension[item.content_type]}`} disabled={sending !== undefined}
                    onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void upload(guide.slug, item, file); }} />
                  <label htmlFor={inputId} className={own.upload} data-disabled={sending !== undefined}><Upload size={15} aria-hidden="true" />{item.size_bytes !== null ? "Replace" : "Upload"}</label>
                </td>
              </tr>;
            })}</tbody>
          </table>
        </div>
      </SectionCard>;
    }) : error ? null : <p className={own.file}>Checking storage…</p>}
  </AdminShell>;
}
