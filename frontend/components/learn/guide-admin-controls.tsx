"use client";

import { RotateCcw, Trash2 } from "lucide-react";
import { useState } from "react";
import styles from "@/components/learn/learn.module.css";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import type { Guide } from "@/lib/learn/types";
import type { GuideState } from "@/lib/learn/use-guide-states";

type Props = {
  guide: Guide;
  state: GuideState;
  onChange: (state: GuideState) => Promise<void>;
};

/** Workspace Admin controls for one guide: show or hide it, delete it from the workspace, restore it. */
export function GuideAdminControls({ guide, state, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  const set = async (next: GuideState) => {
    setBusy(true);
    try { await onChange(next); } finally { setBusy(false); }
  };

  if (state === "deleted") return <div className={styles.guideAdmin}>
    <button type="button" className={styles.secondary} disabled={busy} onClick={() => void set("on")}><RotateCcw size={15} aria-hidden="true" />Restore guide</button>
  </div>;

  const off = state === "off";
  return <div className={styles.guideAdmin}>
    <label className={styles.cardSwitch} title={off ? "Only Workspace Admins can open it" : "Everyone it's meant for can open it"}>
      <input type="checkbox" role="switch" checked={!off} disabled={busy} aria-label={`${guide.title}: ${off ? "turned off" : "turned on"}`} onChange={(event) => void set(event.target.checked ? "on" : "off")} />
      <span aria-hidden="true" />{off ? "Turned off" : "Turned on"}
    </label>
    <button type="button" className={styles.cardDelete} disabled={busy} onClick={() => setConfirming(true)} aria-label={`Delete ${guide.title}`}><Trash2 size={15} aria-hidden="true" />Delete</button>
    <ConfirmDialog open={confirming} title={`Delete “${guide.title}”?`}
      description="It disappears from the Learning Center for everyone in this workspace and its link stops working. Workspace Admins can restore it later from Administration → Learning Center."
      confirmLabel="Delete guide" busyLabel="Deleting" busy={busy} onClose={() => setConfirming(false)}
      onConfirm={async () => { await set("deleted"); setConfirming(false); }} />
  </div>;
}
