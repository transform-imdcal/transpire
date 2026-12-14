"use client";

import { Check, Clock3, Play } from "lucide-react";
import { useEffect, useState } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { readProgress, type GuideProgress } from "@/components/learn/progress";
import styles from "@/components/learn/learn.module.css";
import { formatDuration, guideVisible, guides, mediaUrl } from "@/lib/learn/guides";
import { useGuideStates } from "@/lib/learn/use-guide-states";
import { useSession } from "@/lib/use-session";

export function LearningHub() {
  const { session, loading } = useSession();
  const [progress, setProgress] = useState<Record<string, GuideProgress>>({});
  // Guides an admin turned off or deleted (Administration → Learning Center) are left out for everyone.
  const { stateOf, ready } = useGuideStates(Boolean(session));

  useEffect(() => {
    const timer = window.setTimeout(() => setProgress(Object.fromEntries(guides.map((guide) => [guide.slug, readProgress(guide.slug)]))), 0);
    return () => window.clearTimeout(timer);
  }, []);

  if (loading || !session || !ready) return <main className={styles.loading}>Opening the Learning Center</main>;
  const visible = guides.filter((guide) => guideVisible(guide, session.roles) && stateOf(guide.slug) === "on");

  return <AdminShell session={session} active="learn" title="Learning Center">
    {visible.length ? <ul className={styles.hub}>
      {visible.map((guide) => {
        const state = progress[guide.slug];
        return <li key={guide.slug}>
          <Link href={`/learn/${guide.slug}`} className={styles.card}>
            <span className={styles.cardPoster}>
              {/* eslint-disable-next-line @next/next/no-img-element -- poster may come from the media CDN */}
              <img src={mediaUrl(guide, guide.video.poster)} alt="" />
              <span className={styles.cardPlay} aria-hidden="true"><Play size={20} /></span>
            </span>
            <span className={styles.cardBody}>
              <strong>{guide.title}</strong>
              <span>{guide.summary}</span>
              <small>
                <span><Clock3 size={13} aria-hidden="true" />{formatDuration(guide.media.duration)} · {guide.steps} steps</span>
                {state?.watched ? <span className={styles.watched}><Check size={13} aria-hidden="true" />Watched</span>
                  : state?.position ? <span className={styles.inProgress}>Resume {formatDuration(state.position)}</span> : null}
              </small>
            </span>
          </Link>
        </li>;
      })}
    </ul> : <p className={styles.hubEmpty}>No guides are available in your workspace right now.</p>}
  </AdminShell>;
}
