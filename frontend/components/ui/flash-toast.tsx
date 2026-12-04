"use client";

import { CheckCircle2, X } from "lucide-react";
import { useEffect, useState } from "react";
import styles from "./flash-toast.module.css";

const KEY = "transpire:flash";

/** Queue a toast for the next page, e.g. just before redirecting after a submit. */
export function queueFlashToast(text: string) {
  try { window.sessionStorage.setItem(KEY, text); } catch { /* storage blocked: no toast */ }
}

/** Shows a toast queued by the previous page, once, then clears it. */
export function FlashToast() {
  const [text, setText] = useState("");

  useEffect(() => {
    let queued = "";
    try { queued = window.sessionStorage.getItem(KEY) ?? ""; window.sessionStorage.removeItem(KEY); } catch { /* storage blocked */ }
    if (!queued) return;
    const show = window.setTimeout(() => setText(queued), 0);
    const hide = window.setTimeout(() => setText(""), 6000);
    return () => { window.clearTimeout(show); window.clearTimeout(hide); };
  }, []);

  if (!text) return null;
  return <div className={styles.slot}>
    <div className={styles.toast} role="status" aria-live="polite">
      <CheckCircle2 size={18} aria-hidden="true" /><p>{text}</p>
      <button type="button" onClick={() => setText("")} aria-label="Dismiss notification"><X size={16} aria-hidden="true" /></button>
    </div>
  </div>;
}
