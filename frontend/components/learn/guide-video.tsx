"use client";

import { Play, RotateCcw } from "lucide-react";
import { useEffect, useImperativeHandle, useRef, useState, type Ref } from "react";
import { formatDuration, mediaUrl, sceneStart } from "@/lib/learn/guides";
import type { Guide } from "@/lib/learn/types";
import { markWatched, readProgress, savePosition } from "./progress";
import styles from "./learn.module.css";

export type GuideVideoHandle = { playFrom: (seconds: number) => void };

/**
 * The guide's video with a chapter strip under it. Chapters seek; the one playing is highlighted.
 * The position is remembered in this browser so the page can offer to resume.
 */
export function GuideVideo({ guide, autoPlay, ref }: { guide: Guide; autoPlay: boolean; ref?: Ref<GuideVideoHandle> }) {
  const video = useRef<HTMLVideoElement>(null);
  const section = useRef<HTMLElement>(null);
  const [time, setTime] = useState(0);
  const [resumeAt, setResumeAt] = useState<number | null>(null);
  const lastSaved = useRef(0);
  const duration = guide.media.duration;
  const [src, setSrc] = useState<string>();
  const wantsPlay = useRef(false);
  const retries = useRef(0);
  const recover = useRef<{ at: number; play: boolean } | null>(null);
  const autoPlayPending = useRef(autoPlay);

  // One file per screen size, chosen here rather than with <source media>, so a failed signed
  // link can be swapped for a fresh one without losing the place.
  const sourceUrl = (attempt = 0) => {
    const source = guide.video.sources.find((entry) => !entry.media || window.matchMedia(entry.media).matches) ?? guide.video.sources[guide.video.sources.length - 1];
    const url = mediaUrl(guide, source.file);
    return attempt ? `${url}${url.includes("?") ? "&" : "?"}attempt=${attempt}` : url;
  };

  /** A signed S3 link can expire mid-watch (long pause, rotated credentials): ask the API for a new one. */
  const onError = () => {
    const element = video.current;
    if (!element || retries.current >= 2) return;
    retries.current += 1;
    recover.current = { at: element.currentTime, play: wantsPlay.current };
    setSrc(sourceUrl(retries.current));
  };

  const onLoaded = () => {
    const element = video.current;
    if (!element) return;
    if (autoPlayPending.current) { autoPlayPending.current = false; void element.play().catch(() => undefined); }
    const pending = recover.current;
    if (!pending) return;
    recover.current = null;
    element.currentTime = pending.at;
    if (pending.play) void element.play().catch(() => undefined);
  };

  const chapters = guide.chapters.map((chapter, index) => {
    const start = sceneStart(guide, chapter.scene);
    const next = guide.chapters[index + 1];
    return { ...chapter, start, end: next ? sceneStart(guide, next.scene) : duration };
  });

  const playFrom = (seconds: number) => {
    const element = video.current;
    if (!element) return;
    setResumeAt(null);
    element.currentTime = seconds;
    void element.play().catch(() => undefined);
  };

  useImperativeHandle(ref, () => ({
    playFrom: (seconds) => {
      section.current?.scrollIntoView({ behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
      playFrom(seconds);
    },
  }));

  useEffect(() => {
    const { position } = readProgress(guide.slug);
    const timer = window.setTimeout(() => {
      setSrc(sourceUrl());
      if (!autoPlay && position > 10 && position < duration - 10) setResumeAt(position);
    }, 0);
    return () => window.clearTimeout(timer);
    // Runs once per guide: autoPlay comes from the URL the page opened with.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [guide.slug]);

  const onTime = () => {
    const element = video.current;
    if (!element) return;
    setTime(element.currentTime);
    if (Math.abs(element.currentTime - lastSaved.current) >= 5) {
      lastSaved.current = element.currentTime;
      savePosition(guide.slug, element.currentTime);
    }
  };

  const current = chapters.findLast((chapter) => time >= chapter.start)?.id;

  return <section ref={section} className={styles.player} aria-label="Video">
    <div className={styles.videoFrame}>
      <video
        ref={video}
        controls
        playsInline
        preload="metadata"
        poster={mediaUrl(guide, guide.video.poster)}
        src={src}
        onTimeUpdate={onTime}
        onLoadedMetadata={onLoaded}
        onError={onError}
        onPlaying={() => { retries.current = 0; }}
        onPlay={() => { wantsPlay.current = true; setResumeAt(null); }}
        onPause={() => { wantsPlay.current = false; if (video.current) savePosition(guide.slug, video.current.currentTime); }}
        onEnded={() => markWatched(guide.slug)}
      />
      {resumeAt !== null ? <div className={styles.resume}>
        <button type="button" className={styles.primary} onClick={() => playFrom(resumeAt)}><Play size={16} aria-hidden="true" />Resume at {formatDuration(resumeAt)}</button>
        <button type="button" className={styles.secondary} onClick={() => playFrom(0)}><RotateCcw size={15} aria-hidden="true" />Start over</button>
      </div> : null}
    </div>
    <nav className={styles.chapters} aria-label="Chapters">
      <ol>
        {chapters.map((chapter) => {
          const progress = Math.min(1, Math.max(0, (time - chapter.start) / (chapter.end - chapter.start)));
          return <li key={chapter.id} style={{ flexGrow: chapter.end - chapter.start }}>
            <button type="button" onClick={() => playFrom(chapter.start)} aria-current={current === chapter.id ? "step" : undefined}>
              <span className={styles.chapterBar}><i style={{ transform: `scaleX(${progress})` }} /></span>
              <strong>{chapter.label}</strong>
              <small>{formatDuration(chapter.start)}</small>
            </button>
          </li>;
        })}
      </ol>
    </nav>
  </section>;
}
