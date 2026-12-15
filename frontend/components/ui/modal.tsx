"use client";

import { X } from "lucide-react";
import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import styles from "./modal.module.css";

/**
 * A centred pop-up for working on one thing without leaving the page. Escape or the close button
 * closes it; clicking the backdrop does not, so a stray click never loses someone's place.
 * Rendered at the end of <body>, so a dialog opened from the sticky title bar (or any other
 * layer) still covers the whole page.
 */
export function Modal({ title, subtitle, status, onClose, children, footer, size = "md" }: { title: ReactNode; subtitle?: ReactNode; status?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; size?: "md" | "lg" }) {
  const titleId = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => { close.current = onClose; }, [onClose]);

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.current?.querySelector<HTMLElement>("[data-autofocus], input, select, textarea, button")?.focus();
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.stopPropagation(); close.current(); return; }
      if (event.key !== "Tab" || !dialog.current) return;
      const focusable = [...dialog.current.querySelectorAll<HTMLElement>("a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary")];
      if (!focusable.length) return;
      const first = focusable[0], last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => { document.body.style.overflow = previousOverflow; window.removeEventListener("keydown", onKeyDown, true); previousFocus?.focus(); };
  }, []);

  return createPortal(<div className={styles.layer}>
    <div ref={dialog} className={styles.dialog} data-size={size} role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <header className={styles.head}>
        <div className={styles.titles}><h2 id={titleId}>{title}</h2>{subtitle ? <p>{subtitle}</p> : null}</div>
        {status ? <div className={styles.status}>{status}</div> : null}
        <button type="button" className={styles.close} onClick={onClose} aria-label="Close"><X size={18} aria-hidden="true" /></button>
      </header>
      <div className={styles.body}>{children}</div>
      {footer ? <footer className={styles.foot}>{footer}</footer> : null}
    </div>
  </div>, document.body);
}
