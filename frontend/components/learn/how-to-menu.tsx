"use client";

import { ChevronDown, Compass, PlayCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { formatDuration, guideBySlug } from "@/lib/learn/guides";
import styles from "./learn.module.css";

/** "How to submit" on the idea form: replay the guided tour, or watch the guide's video. */
export function HowToMenu({ className, onTour }: { className: string; onTour: () => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const guide = guideBySlug("submit-an-idea")!;

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false); };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("pointerdown", onPointer); document.removeEventListener("keydown", onKey); };
  }, [open]);

  return <div ref={root} className={styles.howTo}>
    <button type="button" className={className} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Compass size={16} aria-hidden="true" />How to submit<ChevronDown size={15} aria-hidden="true" />
    </button>
    {open ? <div className={styles.howToMenu} role="menu">
      <button type="button" role="menuitem" onClick={() => { setOpen(false); onTour(); }}><Compass size={16} aria-hidden="true" />Replay the tour</button>
      <Link role="menuitem" href={`/learn/${guide.slug}?play=1`} onClick={() => setOpen(false)}><PlayCircle size={16} aria-hidden="true" />Watch the video<small>{formatDuration(guide.media.duration)}</small></Link>
    </div> : null}
  </div>;
}
