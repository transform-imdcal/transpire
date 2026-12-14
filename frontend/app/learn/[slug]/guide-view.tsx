"use client";

import { AlertTriangle, ArrowDown, ArrowLeft, Lightbulb, PlayCircle, Plus } from "lucide-react";
import { useRef } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { AnimatedPane } from "@/components/learn/animated-pane";
import { GuideVideo, type GuideVideoHandle } from "@/components/learn/guide-video";
import { RichText } from "@/components/learn/rich-text";
import styles from "@/components/learn/learn.module.css";
import { formatDuration, guideBySlug, sceneStart } from "@/lib/learn/guides";
import { useGuideStates } from "@/lib/learn/use-guide-states";
import { canContribute, isWorkspaceAdmin } from "@/lib/roles";
import { useSession } from "@/lib/use-session";

export function GuideView({ slug, autoPlay }: { slug: string; autoPlay: boolean }) {
  const { session, loading } = useSession();
  const player = useRef<GuideVideoHandle>(null);
  const guide = guideBySlug(slug)!;
  const { stateOf, ready } = useGuideStates(Boolean(session));

  if (loading || !session || !ready) return <main className={styles.loading}>Opening the guide</main>;
  const state = stateOf(slug);
  const admin = isWorkspaceAdmin(session.roles);
  if (state !== "on" && !admin) return <AdminShell session={session} active="learn" eyebrow={<Link href="/learn">Learning Center</Link>} title={guide.title}>
    <div className={styles.guideBlocked}>
      <p>This guide isn&apos;t available in your workspace. Ask a Workspace Admin if you need it.</p>
      <Link className={styles.secondary} href="/learn"><ArrowLeft size={16} aria-hidden="true" />Back to the Learning Center</Link>
    </div>
  </AdminShell>;

  return <AdminShell
    session={session}
    active="learn"
    eyebrow={<Link href="/learn">Learning Center</Link>}
    title={guide.title}
    description={`${formatDuration(guide.media.duration)} video · ${guide.steps} steps`}
    actions={canContribute(session.roles) ? <Link className={styles.primary} href="/ideas/new/v2"><Plus size={16} aria-hidden="true" />Submit an idea</Link> : undefined}
  >
    {admin && state !== "on" ? <p className={styles.adminNote}>{state === "off" ? "Preview: this guide is turned off, so only Workspace Admins can open it." : "Preview: this guide is deleted from this workspace, so only Workspace Admins can open it."} Change it in <Link href="/admin/learning-media">Administration → Learning Center</Link>.</p> : null}
    <GuideVideo ref={player} guide={guide} autoPlay={autoPlay} />
    <a className={styles.readLink} href="#read-the-guide"><ArrowDown size={15} aria-hidden="true" />Prefer reading?</a>

    <section id="read-the-guide" className={styles.guide} aria-labelledby="read-heading">
      <h2 id="read-heading">Read the guide</h2>
      {guide.chapters.map((chapter) => <section key={chapter.id} className={styles.chapter} aria-labelledby={`chapter-${chapter.id}`}>
        <h3 id={`chapter-${chapter.id}`}>{chapter.step ? <span className={styles.stepBadge}>{chapter.step}</span> : null}{chapter.step ? `Step ${chapter.step} · ` : ""}{chapter.title}</h3>
        {chapter.topics.map((topic) => <article key={topic.id} id={topic.id} className={styles.topic}>
          <div className={styles.topicText}>
            <h4>{topic.title}</h4>
            <ul>{topic.points.map((point) => <li key={point}><RichText text={point} /></li>)}</ul>
            {topic.tip ? <p className={styles.tip}><Lightbulb size={15} aria-hidden="true" /><span><strong>Tip</strong> <RichText text={topic.tip} /></span></p> : null}
            {topic.mistake ? <p className={styles.mistake}><AlertTriangle size={15} aria-hidden="true" /><span><strong>Common mistake</strong> <RichText text={topic.mistake} /></span></p> : null}
            <button type="button" className={styles.watchPart} onClick={() => player.current?.playFrom(sceneStart(guide, topic.scene))}>
              <PlayCircle size={16} aria-hidden="true" />Watch this part <small>{formatDuration(sceneStart(guide, topic.scene))}</small>
            </button>
          </div>
          <AnimatedPane guide={guide} beats={topic.pane} alt={topic.alt} />
        </article>)}
      </section>)}
    </section>
  </AdminShell>;
}
