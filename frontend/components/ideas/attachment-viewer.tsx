"use client";

import { ChevronLeft, ChevronRight, EyeOff, Loader2, X } from "lucide-react";
import { useEffect, useRef, useState, type SyntheticEvent } from "react";
import { apiUrl } from "@/lib/api";
import styles from "./attachment-viewer.module.css";

type Props = {
  ideaId: string;
  attachmentId: string;
  fileName: string;
  pageCount: number;
  onClose: () => void;
};

const block = (event: SyntheticEvent) => event.preventDefault();

/**
 * View-only document viewer. The server sends each page as an image with the viewer's name and the
 * time burned in, so the original file never reaches the browser and any screenshot carries the mark.
 * Right-click, drag, copy and print are switched off here as a nudge; the watermark is the real control.
 */
export function AttachmentViewer({ ideaId, attachmentId, fileName, pageCount, onClose }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const pages = useRef<Array<HTMLDivElement | null>>([]);
  const [current, setCurrent] = useState(0);
  // One timezone for the whole session so every page carries the same local time format.
  const [tz] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC");
  // A fresh token per opening: pages are never served from cache, so each view gets its own timestamp.
  const [token] = useState(() => Date.now().toString(36));

  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    element.showModal();
    const onKey = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();
      if ((event.metaKey || event.ctrlKey) && (key === "s" || key === "p" || key === "c")) event.preventDefault();
    };
    window.addEventListener("keydown", onKey, true);
    document.documentElement.dataset.viewerOpen = "true";
    return () => { window.removeEventListener("keydown", onKey, true); delete document.documentElement.dataset.viewerOpen; };
  }, []);

  useEffect(() => {
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) setCurrent(Number((entry.target as HTMLElement).dataset.page));
    }, { root: dialog.current, threshold: 0.55 });
    pages.current.forEach((page) => page && observer.observe(page));
    return () => observer.disconnect();
  }, [pageCount]);

  const go = (index: number) => pages.current[Math.max(0, Math.min(pageCount - 1, index))]?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <dialog ref={dialog} className={styles.viewer} aria-label={`${fileName}, view only`} onClose={onClose} onCancel={onClose} onContextMenu={block} onCopy={block} onDragStart={block}>
      <header className={styles.bar}>
        <div className={styles.title}><strong title={fileName}>{fileName}</strong><small><EyeOff size={13} aria-hidden="true" />View only · watermarked with your name and the time</small></div>
        {pageCount > 1 ? <div className={styles.pager}>
          <button type="button" onClick={() => go(current - 1)} disabled={current === 0} aria-label="Previous page"><ChevronLeft size={18} /></button>
          <span aria-live="polite">Page {current + 1} of {pageCount}</span>
          <button type="button" onClick={() => go(current + 1)} disabled={current >= pageCount - 1} aria-label="Next page"><ChevronRight size={18} /></button>
        </div> : null}
        <button type="button" className={styles.close} onClick={() => dialog.current?.close()} aria-label="Close viewer"><X size={20} /></button>
      </header>
      <div className={styles.pages}>
        {Array.from({ length: pageCount }, (_, index) => (
          <div key={index} ref={(node) => { pages.current[index] = node; }} data-page={index} className={styles.page}>
            <PageImage src={apiUrl(`/ideas/${ideaId}/attachments/${attachmentId}/pages/${index}?tz=${encodeURIComponent(tz)}&v=${token}`)} label={`${fileName}, page ${index + 1}`} eager={index < 2} />
          </div>
        ))}
      </div>
    </dialog>
  );
}

function PageImage({ src, label, eager }: { src: string; label: string; eager: boolean }) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  return <>
    {state !== "ready" ? <span className={styles.pageState}>{state === "failed" ? "This page couldn't be shown." : <><Loader2 size={22} className={styles.spin} aria-hidden="true" />Loading page…</>}</span> : null}
    {/* eslint-disable-next-line @next/next/no-img-element -- authenticated, per-view watermarked image */}
    <img src={src} alt={label} loading={eager ? "eager" : "lazy"} draggable={false} onLoad={() => setState("ready")} onError={() => setState("failed")} data-state={state} />
  </>;
}
