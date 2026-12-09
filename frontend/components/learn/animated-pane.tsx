"use client";

import { Pause, Play } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { shotUrl } from "@/lib/learn/guides";
import type { Beat, Guide, Rect } from "@/lib/learn/types";
import styles from "./learn.module.css";

/** Screenshots are 1600 CSS px wide; the pane shows a 16:9 window onto them. */
const PAGE_W = 1600;
const VIEW_H = 56.25; // 16:9 height, in % of the pane width
const DEFAULT_HOLD = 2200;
const LOOP_PAUSE = 2400;

type Camera = { x: number; y: number; z: number; callout: { left: number; top: number; width: number; height: number } | null };

/**
 * Where to put the camera for a beat. All values are in % of the pane's width (cqw), so the pane
 * scales without any measuring: zoom to the focused element, keep it centred, never show past the
 * screenshot's edges.
 */
function cameraFor(rect: Rect | undefined, shotHeight: number): Camera {
  if (!rect) return { x: 0, y: 0, z: 1, callout: null };
  const z = Math.max(1, Math.min(2.2, PAGE_W / (rect.w + 260), 900 / (rect.h + 220)));
  const unit = (100 / PAGE_W) * z; // page px → cqw at this zoom
  const cx = rect.x + rect.w / 2, cy = rect.y + rect.h / 2;
  const x = Math.min(0, Math.max(100 - 100 * z, 50 - cx * unit));
  const y = Math.min(0, Math.max(VIEW_H - shotHeight * unit, VIEW_H / 2 - cy * unit));
  const pad = 6;
  return { x, y, z, callout: { left: x + (rect.x - pad) * unit, top: y + (rect.y - pad) * unit, width: (rect.w + pad * 2) * unit, height: (rect.h + pad * 2) * unit } };
}

/**
 * A real screen from the form, animated with CSS: the camera eases to the element being
 * explained and a red callout names it. It plays only while on screen, can be paused, and
 * shows its last frame still when the reader prefers less motion.
 */
export function AnimatedPane({ guide, beats, alt }: { guide: Guide; beats: Beat[]; alt: string }) {
  const root = useRef<HTMLElement>(null);
  const [near, setNear] = useState(false);
  const [visible, setVisible] = useState(false);
  const [reduced, setReduced] = useState(false);
  const [paused, setPaused] = useState(false);
  const [index, setIndex] = useState(0);

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    const sync = () => { setReduced(query.matches); if (query.matches) setIndex(beats.length - 1); };
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, [beats.length]);

  // Load the screenshots a little before the pane scrolls in; play only while most of it is visible.
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    const loader = new IntersectionObserver(([entry]) => { if (entry.isIntersecting) { setNear(true); loader.disconnect(); } }, { rootMargin: "600px 0px" });
    const player = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), { threshold: 0.55 });
    loader.observe(element);
    player.observe(element);
    return () => { loader.disconnect(); player.disconnect(); };
  }, []);

  const playing = visible && near && !reduced && !paused && beats.length > 1;
  useEffect(() => {
    if (!playing) return;
    const last = index === beats.length - 1;
    const hold = (beats[index].hold ?? DEFAULT_HOLD) + (last ? LOOP_PAUSE : 0);
    const timer = window.setTimeout(() => setIndex(last ? 0 : index + 1), hold);
    return () => window.clearTimeout(timer);
  }, [beats, index, playing]);

  const beat = beats[index];
  const shot = guide.media.shots[beat.shot];
  const camera = cameraFor(beat.focus ? shot?.rects[beat.focus] : undefined, shot?.h ?? 900);
  // One dot per stop; flipbook frames belong to the stop they lead up to.
  const stops = beats.flatMap((item, i) => (item.hold ?? DEFAULT_HOLD) >= 1000 ? [i] : []);
  const activeStop = stops.find((stop) => stop >= index);
  const shotsInPane = [...new Set(beats.map((item) => item.shot))];
  // Flipbook frames (short holds) swap instantly; scene changes crossfade.
  const quick = (beats[index].hold ?? DEFAULT_HOLD) < 1000 || (beats[index - 1]?.hold ?? DEFAULT_HOLD) < 1000;

  return <figure ref={root} className={styles.pane}>
    <div className={styles.paneChrome} aria-hidden="true"><i /><i /><i /></div>
    <div className={styles.paneView} role="img" aria-label={alt} data-quick={quick}>
      <div className={styles.paneCamera} style={{ transform: `translate(${camera.x}cqw, ${camera.y}cqw) scale(${camera.z})` }}>
        {near ? shotsInPane.map((name) => (
          // eslint-disable-next-line @next/next/no-img-element -- frames are positioned by the camera, not laid out
          <img key={name} src={shotUrl(guide, name)} alt="" decoding="async" data-active={name === beat.shot} />
        )) : null}
      </div>
      {camera.callout && beat.label ? <div
        key={`${beat.focus}-${beat.label}`}
        className={styles.callout}
        style={{ left: `${camera.callout.left}cqw`, top: `${camera.callout.top}cqw`, width: `${camera.callout.width}cqw`, height: `${camera.callout.height}cqw` }}
        data-below={camera.callout.top < 6}
      ><span>{beat.label}</span></div> : null}
    </div>
    {beats.length > 1 && !reduced ? <button type="button" className={styles.paneToggle} onClick={() => setPaused(!paused)} aria-label={paused ? "Play animation" : "Pause animation"}>
      {paused ? <Play size={14} aria-hidden="true" /> : <Pause size={14} aria-hidden="true" />}
    </button> : null}
    {stops.length > 1 ? <ol className={styles.paneDots} aria-hidden="true">{stops.map((stop) => <li key={stop} data-active={stop === activeStop} />)}</ol> : null}
  </figure>;
}
