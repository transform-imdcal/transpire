"use client";

import { Award, Check, Copy, Handshake, Info, Lock, Mail, RefreshCw, ThumbsUp, Trophy, UserPlus, UsersRound } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { AdminShell } from "@/components/admin/admin-shell";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { IdeaStatusPill, ideaStatusLabel } from "@/components/ui/idea-status";
import { Modal } from "@/components/ui/modal";
import { PersonAvatar } from "@/components/ui/person-avatar";
import { SectionCard } from "@/components/ui/workspace";
import { apiRequest } from "@/lib/api";
import { useSession } from "@/lib/use-session";
import { useTenantRouter as useRouter } from "@/lib/use-tenant-router";
import styles from "./public-profile.module.css";

type Day = { date: string; count: number };
type SharedIdea = { id: string; reference: string; title: string; status: string; viewer_role: string; person_role: string };
type ActionIdea = { id: string; reference: string; title: string; status: string; endorse_blocked: string | null; team_blocked: string | null };
export type Profile = {
  user_id: string;
  display_name: string;
  email: string;
  role: string;
  site: string | null;
  department: string | null;
  organisation: string | null;
  has_photo: boolean;
  photo_version: number | null;
  last_signed_in_on: string | null;
  active: boolean;
  is_me: boolean;
  contribution: { financial_year: number; submitted: number; approved: number; implemented: number; endorsements_received: number; savings_lakhs: number | null; calendar: Day[] };
  standing: { rank: number | null; people_ranked: number; ranked_by: "savings" | "delivery" };
  shared_ideas: SharedIdea[];
  my_ideas: ActionIdea[];
  can_request: boolean;
};
type Ask = "endorse" | "team";

const roleWords: Record<string, string> = { owner: "owner", team: "team member", endorser: "endorser" };

export function PublicProfile({ userId }: { userId: string }) {
  const router = useRouter();
  const { session, loading } = useSession();
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  const [ask, setAsk] = useState<Ask | null>(null);
  const [sent, setSent] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      const response = await apiRequest(`/people/${userId}`);
      if (response.status === 401) return router.replace("/sign-in");
      if (response.status === 404) { setError("This person isn't in your workspace."); return; }
      if (!response.ok) throw new Error();
      setProfile(await response.json() as Profile);
    } catch {
      setError("This profile couldn't be loaded. Check your connection, then retry.");
    }
  }, [router, userId]);

  useEffect(() => {
    if (!session) return;
    const timer = window.setTimeout(() => void load(), 0);
    return () => window.clearTimeout(timer);
  }, [load, session]);

  if (loading || !session) return <main className={styles.loading}>Opening the profile</main>;
  const firstName = profile?.display_name.split(" ")[0] ?? "";

  return (
    <AdminShell session={session} active="people" title={profile?.display_name ?? "Profile"}>
      {error ? <div className={styles.error} role="alert"><span>{error}</span>{error.startsWith("This profile") ? <button type="button" onClick={() => void load()}><RefreshCw size={14} aria-hidden="true" />Retry</button> : null}</div> : null}
      {sent ? <div className={styles.sent} role="status"><Check size={15} aria-hidden="true" />{sent}</div> : null}
      {profile ? (
        <div className={styles.layout}>
          <Identity profile={profile} onAsk={setAsk} />
          <Contribution profile={profile} />
          <Recognition profile={profile} />
          {profile.shared_ideas.length ? (
            <SectionCard icon={<Handshake size={17} />} title={`You and ${firstName}`} description="Ideas you're both part of. Only you see this.">
              <ul className={styles.shared}>
                {profile.shared_ideas.map((idea) => (
                  <li key={idea.id}>
                    <Link href={`/ideas/${idea.id}`}><span>{idea.reference}</span><strong>{idea.title}</strong></Link>
                    <small>You: {roleWords[idea.viewer_role] ?? idea.viewer_role} · {firstName}: {roleWords[idea.person_role] ?? idea.person_role}</small>
                    <IdeaStatusPill status={idea.status} />
                  </li>
                ))}
              </ul>
            </SectionCard>
          ) : null}
        </div>
      ) : !error ? <div className={styles.skeleton} aria-label="Loading the profile"><span /><span /></div> : null}
      {profile && ask ? <IdeaPicker profile={profile} initial={ask} onClose={() => setAsk(null)} onSent={(text) => { setAsk(null); setSent(text); void load(); }} /> : null}
    </AdminShell>
  );
}

function Identity({ profile, onAsk }: { profile: Profile; onAsk: (ask: Ask) => void }) {
  const endorseable = profile.my_ideas.some((idea) => !idea.endorse_blocked);
  const teamable = profile.my_ideas.some((idea) => !idea.team_blocked);
  const actions = profile.is_me ? <Link className={styles.secondary} href="/profile?tab=settings">Edit your profile</Link> : profile.can_request ? (
    <div className={styles.actions}>
      <button type="button" className={styles.primary} onClick={() => onAsk("endorse")} disabled={!endorseable} title={endorseable ? undefined : profile.my_ideas.length ? "None of your ideas can ask them right now" : "Submit an idea first"}><ThumbsUp size={15} aria-hidden="true" />Ask to endorse</button>
      <button type="button" className={styles.secondary} onClick={() => onAsk("team")} disabled={!teamable} title={teamable ? undefined : "None of your approved ideas can add them"}><UserPlus size={15} aria-hidden="true" />Invite to team</button>
    </div>
  ) : null;
  return <ProfileHeader profile={profile} actions={actions} />;
}

/** Who someone is: the top of a public profile, and of your own. */
export function ProfileHeader({ profile, actions, photo, signedInText }: { profile: Profile; actions?: ReactNode; photo?: ReactNode; signedInText?: string }) {
  const [copied, setCopied] = useState(false);
  const place = [profile.site, profile.department, profile.organisation].filter(Boolean).join(" · ");
  const copy = () => {
    void navigator.clipboard?.writeText(profile.email).then(() => { setCopied(true); window.setTimeout(() => setCopied(false), 1600); });
  };
  return (
    <section className={styles.identity} aria-label="Who they are">
      {photo ?? <PersonAvatar name={profile.display_name} userId={profile.user_id} photoVersion={profile.has_photo ? profile.photo_version : null} size="lg" />}
      <div className={styles.who}>
        <h2>{profile.display_name}<span className={styles.role}>{profile.role}</span>{profile.active ? null : <span className={styles.inactive}>No longer active</span>}</h2>
        {place ? <p>{place}</p> : null}
        <div className={styles.contact}>
          <a href={`mailto:${profile.email}`}><Mail size={14} aria-hidden="true" />{profile.email}</a>
          <button type="button" onClick={copy} aria-label={`Copy ${profile.email}`}>{copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}</button>
          <span className={styles.seen}>{signedInText ?? signedIn(profile.last_signed_in_on)}</span>
        </div>
      </div>
      {actions}
    </section>
  );
}

/** Private savings: your own figure, shown to you even when colleagues can't see it. */
export type PrivateSavings = { lakhs: number; isPublic: boolean };

export function Contribution({ profile, privateSavings }: { profile: Profile; privateSavings?: PrivateSavings }) {
  const c = profile.contribution;
  const weeks = useMemo(() => {
    const cells: Array<Day | null> = [...c.calendar];
    const first = c.calendar[0] ? new Date(`${c.calendar[0].date}T00:00:00`).getDay() : 0;
    return [...Array.from({ length: first }, () => null), ...cells];
  }, [c.calendar]);
  const year = `FY ${c.financial_year}–${String(c.financial_year + 1).slice(-2)}`;
  return (
    <SectionCard icon={<UsersRound size={17} />} title="Contribution" description={`${year}, April to March`}>
      <dl className={styles.stats}>
        <div><dt>Ideas submitted</dt><dd>{c.submitted}</dd></div>
        <div><dt>Approved</dt><dd>{c.approved}</dd></div>
        <div><dt>Implemented</dt><dd>{c.implemented}</dd></div>
        <div><dt>Endorsements received</dt><dd>{c.endorsements_received}</dd></div>
        {privateSavings ? <div className={privateSavings.isPublic ? undefined : styles.privateStat}><dt>Savings</dt><dd>{lakhs(privateSavings.lakhs)}</dd>{privateSavings.isPublic ? null : <Link href="/profile?tab=settings#privacy" className={styles.hiddenNote}><Lock size={12} aria-hidden="true" />Hidden from colleagues</Link>}</div>
          : c.savings_lakhs !== null ? <div><dt>Savings</dt><dd>{lakhs(c.savings_lakhs)}</dd></div> : null}
      </dl>
      <div className={styles.graphFrame}>
        <div className={styles.graph} aria-label="Ideas submitted over the last 12 months">
          {weeks.map((day, index) => day ? <span key={day.date} data-level={Math.min(day.count, 4)} title={`${day.date}: ${day.count} ${day.count === 1 ? "idea" : "ideas"}`} /> : <i key={`blank-${index}`} />)}
        </div>
      </div>
      <div className={styles.legend}><span>Last 12 months</span><span className={styles.scale}>Less{[0, 1, 2, 3, 4].map((level) => <i key={level} data-level={level} />)}More</span></div>
    </SectionCard>
  );
}

export function Recognition({ profile }: { profile: Profile }) {
  const { rank, people_ranked: total, ranked_by: by } = profile.standing;
  const year = `FY ${profile.contribution.financial_year}–${String(profile.contribution.financial_year + 1).slice(-2)}`;
  const podium = rank !== null && rank <= 3 ? rank : undefined;
  return (
    <SectionCard icon={<Award size={17} />} title="Recognition">
      {rank !== null ? (
        <div className={styles.rank} data-podium={podium}>
          <span aria-hidden="true">{podium ? <Trophy size={18} /> : null}#{rank}</span>
          <div><strong>{podium ? ["Gold", "Silver", "Bronze"][podium - 1] : "On the leaderboard"}</strong><small>Rank {rank} of {total} on the {year} leaderboard, by {by === "savings" ? "savings" : "ideas implemented"}</small></div>
          <Link href="/leaderboard">View leaderboard</Link>
        </div>
      ) : <p className={styles.empty}><Info size={15} aria-hidden="true" />Not on the {year} leaderboard yet.</p>}
    </SectionCard>
  );
}

function IdeaPicker({ profile, initial, onClose, onSent }: { profile: Profile; initial: Ask; onClose: () => void; onSent: (text: string) => void }) {
  const [ask, setAsk] = useState<Ask>(initial);
  const [chosen, setChosen] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const firstName = profile.display_name.split(" ")[0];
  const blocked = (idea: ActionIdea) => ask === "endorse" ? idea.endorse_blocked : idea.team_blocked;
  const ideas = useMemo(() => [...profile.my_ideas].sort((a, b) => Number(Boolean(blocked(a))) - Number(Boolean(blocked(b)))), [profile.my_ideas, ask]); // eslint-disable-line react-hooks/exhaustive-deps
  const eligible = ideas.filter((idea) => !blocked(idea));
  const selected = eligible.some((idea) => idea.id === chosen) ? chosen : eligible.length === 1 ? eligible[0].id : "";

  const send = async () => {
    if (!selected) return;
    setBusy(true); setError("");
    try {
      const response = ask === "endorse"
        ? await apiRequest(`/ideas/${selected}/endorsements`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user_ids: [profile.user_id], message: message.trim() }) })
        : await apiRequest(`/people/${profile.user_id}/team-invitations`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ idea_id: selected }) });
      const payload = await response.json().catch(() => ({})) as { detail?: string; outcome?: string };
      if (!response.ok) throw new Error(typeof payload.detail === "string" ? payload.detail : "That didn't go through. Try again.");
      const idea = ideas.find((entry) => entry.id === selected);
      onSent(ask === "endorse"
        ? `Asked ${firstName} to endorse ${idea?.reference}.`
        : payload.outcome === "invited" ? `Invited ${firstName} to the ${idea?.reference} project team.` : `Added ${firstName} to the ${idea?.reference} charter team.`);
    } catch (caught) {
      setError((caught as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title={ask === "endorse" ? `Ask ${firstName} to endorse` : `Invite ${firstName} to a team`}
      subtitle="Choose one of your ideas."
      onClose={onClose}
      footer={<><button type="button" className={styles.secondary} onClick={onClose}>Cancel</button><button type="button" className={styles.primary} onClick={() => void send()} disabled={!selected || busy}>{busy ? "Sending…" : ask === "endorse" ? "Ask to endorse" : "Invite to team"}</button></>}
    >
      <div className={styles.tabs} role="group" aria-label="What to ask">
        <button type="button" aria-pressed={ask === "endorse"} onClick={() => setAsk("endorse")}><ThumbsUp size={14} aria-hidden="true" />Ask to endorse</button>
        <button type="button" aria-pressed={ask === "team"} onClick={() => setAsk("team")}><UserPlus size={14} aria-hidden="true" />Invite to team</button>
      </div>
      {ideas.length ? (
        <fieldset className={styles.choices}>
          <legend className={styles.hidden}>Your ideas</legend>
          {ideas.map((idea) => {
            const reason = blocked(idea);
            return (
              <label key={idea.id} data-disabled={Boolean(reason)}>
                <input type="radio" name="idea" value={idea.id} checked={selected === idea.id} disabled={Boolean(reason)} onChange={() => setChosen(idea.id)} />
                <span><small>{idea.reference} · {ideaStatusLabel(idea.status)}</small><strong>{idea.title}</strong>{reason ? <em>{reason}</em> : null}</span>
              </label>
            );
          })}
        </fieldset>
      ) : <p className={styles.empty}><Info size={15} aria-hidden="true" />You have no ideas yet. <Link href="/ideas/new/v2">Submit an idea</Link></p>}
      {ask === "endorse" ? (
        <label className={styles.message}>Message <small>(optional)</small><textarea value={message} maxLength={500} rows={3} onChange={(event) => setMessage(event.target.value)} placeholder={`Why ${firstName}'s support matters`} /></label>
      ) : <p className={styles.note}><Info size={14} aria-hidden="true" />Before the charter is submitted they join the charter team. After that they get a project invitation to accept.</p>}
      {error ? <p className={styles.formError} role="alert">{error}</p> : null}
    </Modal>
  );
}

export function signedIn(day: string | null) {
  if (!day) return "Hasn't signed in yet";
  const days = Math.round((new Date(new Date().toDateString()).getTime() - new Date(`${day}T00:00:00`).getTime()) / 86_400_000);
  if (days <= 0) return "Signed in today";
  if (days === 1) return "Last signed in yesterday";
  if (days < 30) return `Last signed in ${days} days ago`;
  return `Last signed in ${new Date(`${day}T00:00:00`).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}`;
}

export function lakhs(value: number) {
  if (value >= 100) return `₹${(value / 100).toFixed(2)} Cr`;
  return `₹${value.toFixed(value >= 10 ? 1 : 2)} L`;
}
