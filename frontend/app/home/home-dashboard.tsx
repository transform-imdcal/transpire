"use client";

import { ArrowDownRight, ArrowRight, ArrowUpRight, Building2, Clock3, FolderKanban, Lightbulb, Percent, ShieldCheck, Sparkles, Trophy, Users } from "lucide-react";
import { useState, type ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { PersonLink } from "@/components/ui/person-link";
import styles from "./home-dashboard.module.css";

export type Dashboard = {
  period_label: string; shows_money: boolean;
  financial_year: number; financial_years?: number[]; sites?: Array<{ id: string; name: string }>; site_id?: string | null; month?: string | null; months?: string[];
  kpis: Array<{ key: string; label: string; value: string | number; unit: "count" | "lakhs"; this_month: string | number | null; last_month: string | number | null }>;
  ideas_per_person: string; pending: number; kaizens: number; projects: number; participation_percent: string; cost_avoidance: string | null;
  funnel: Array<{ key: string; label: string; count: number }>;
  categories: Array<{ key: string; label: string; count: number }>;
  statuses?: Array<{ key: string; label: string; count: number }>;
  impacts?: Array<{ key: string; label: string; count: number }>;
  savings_months: Array<{ month: string; plan: string; actual: string }>;
};
export type Board = {
  shows_savings: boolean;
  employees: Array<{ key: string; name: string; submitted: number; implemented: number; savings: string | null; is_me?: boolean }>;
  sites: Array<{ key: string; name: string; submitted: number; implemented: number; savings: string | null }>;
};
export type RecentIdea = { id: string; reference: string; title: string; idea_type: string; category: string | null; status: string | null; submitted_at: string | null; estimated_annual_saving?: string | null };

const kpiIcons: Record<string, ReactNode> = { submitted: <Lightbulb size={17} />, implemented: <ShieldCheck size={17} />, contributors: <Users size={17} />, value: <Sparkles size={17} /> };

/** Headline numbers, as on the URS Home: value, and how this month compares with last month. */
export function DashboardKpis({ dashboard }: { dashboard: Dashboard }) {
  return <section className={styles.kpis} aria-label={`Organisation at a glance, ${dashboard.period_label}`}>
    {dashboard.kpis.map((kpi) => <div key={kpi.key} className={styles.kpi} data-kpi={kpi.key}>
      <span className={styles.kpiIcon} aria-hidden="true">{kpiIcons[kpi.key]}</span>
      <div><strong>{kpi.unit === "lakhs" ? lakhs(kpi.value) : Number(kpi.value).toLocaleString("en-IN")}</strong><span>{kpi.label}</span><Trend kpi={kpi} /></div>
    </div>)}
  </section>;
}

function Trend({ kpi }: { kpi: Dashboard["kpis"][number] }) {
  if (kpi.this_month === null || kpi.this_month === undefined) return <small className={styles.trend}>{kpiNote(kpi.key)}</small>;
  const now = Number(kpi.this_month), before = Number(kpi.last_month ?? 0);
  const amount = kpi.unit === "lakhs" ? lakhs(now) : now.toLocaleString("en-IN");
  if (before > 0) {
    const change = Math.round(((now - before) / before) * 100);
    const up = change >= 0;
    return <small className={styles.trend} data-direction={up ? "up" : "down"}>{up ? <ArrowUpRight size={13} aria-hidden="true" /> : <ArrowDownRight size={13} aria-hidden="true" />}{up ? "+" : ""}{change}% vs last month</small>;
  }
  return <small className={styles.trend} data-direction={now > 0 ? "up" : undefined}>{now > 0 ? <ArrowUpRight size={13} aria-hidden="true" /> : null}{amount} this month</small>;
}
function kpiNote(key: string) { return key === "implemented" ? "Projects closed as a success" : "This financial year"; }

/** The URS "Dashboard overview" chips. */
export function DashboardOverview({ dashboard }: { dashboard: Dashboard }) {
  const items: Array<[ReactNode, string, string]> = [
    [<Users key="i" size={14} />, "Ideas per person", dashboard.ideas_per_person],
    [<Clock3 key="i" size={14} />, "Pending approval", String(dashboard.pending)],
    [<Sparkles key="i" size={14} />, "Kaizens", String(dashboard.kaizens)],
    [<FolderKanban key="i" size={14} />, "Projects", String(dashboard.projects)],
    [<Percent key="i" size={14} />, "Participation", `${Number(dashboard.participation_percent).toFixed(0)}%`],
    ...(dashboard.cost_avoidance !== null ? [[<ShieldCheck key="i" size={14} />, "Cost avoidance", lakhs(dashboard.cost_avoidance)] as [ReactNode, string, string]] : []),
  ];
  return <ul className={styles.overview} aria-label="Dashboard overview">{items.map(([icon, label, value]) => <li key={label}><span aria-hidden="true">{icon}</span>{label}<strong>{value}</strong></li>)}</ul>;
}

/**
 * The URS dashboard grid: savings trend, then how this year's ideas split by type, category and
 * stage (donuts), then the funnel and what they improve (bars).
 */
export function DashboardCharts({ dashboard, board, recent }: { dashboard: Dashboard; board: Board | null; recent: RecentIdea[] }) {
  const statuses = dashboard.statuses ?? [];
  const impacts = dashboard.impacts ?? [];
  return <div className={styles.charts}>
    {dashboard.shows_money ? <SavingsChart months={dashboard.savings_months} /> : null}
    <Donut title="Kaizen vs Project" subtitle="Ideas submitted this year" slices={[{ key: "kaizen", label: "Kaizen", value: dashboard.kaizens }, { key: "project", label: "Project", value: dashboard.projects }]} empty="No ideas submitted this year yet." />
    <Donut title="By category" subtitle="Ideas submitted this year" slices={dashboard.categories.map((item) => ({ key: item.key, label: item.label, value: item.count }))} empty="No ideas submitted this year yet." />
    <Donut title="Where ideas are now" subtitle="This year's ideas by stage" slices={statuses.map((item) => ({ key: item.key, label: item.label, value: item.count }))} empty="No ideas submitted this year yet." />
    <BarList title="Idea funnel" subtitle={dashboard.period_label} rows={dashboard.funnel.map((step, index) => ({ key: step.key, label: step.label, value: step.count, note: index > 0 && dashboard.funnel[0].count ? `${Math.round((step.count / dashboard.funnel[0].count) * 100)}%` : undefined }))} empty="No ideas submitted this year yet." />
    <BarList title="SQDCP impact" subtitle="Ideas per area · can tick several" rows={impacts.map((item) => ({ key: item.key, label: item.label, value: item.count }))} empty="No ideas submitted this year yet." />
    <DashboardPeople board={board} recent={recent} />
  </div>;
}

type Slice = { key: string; label: string; value: number };

/**
 * Donut with its legend beside it. Slices keep a fixed colour by position in the list the server
 * sends (never re-sorted here), a 2px surface gap between them, and the total in the middle.
 * Hover or focus a slice or legend row to read its share in the centre.
 */
function Donut({ title, subtitle, slices, empty }: { title: string; subtitle: string; slices: Slice[]; empty: string }) {
  const [active, setActive] = useState<number | null>(null);
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  const radius = 42, circumference = 2 * Math.PI * radius;
  const gap = slices.filter((slice) => slice.value > 0).length > 1 ? 2.2 : 0;
  const lengths = slices.map((slice) => total ? (slice.value / total) * circumference : 0);
  const arcs = lengths.map((length, index) => ({ index, start: lengths.slice(0, index).reduce((sum, value) => sum + value, 0), length: Math.max(0, length - gap) }));
  const focus = active !== null ? slices[active] : null;
  const percent = (value: number) => total ? Math.round((value / total) * 100) : 0;
  return <figure className={styles.panel}>
    <figcaption><strong>{title}</strong><span>{subtitle}</span></figcaption>
    {total ? <div className={styles.donutBody} onMouseLeave={() => setActive(null)}>
      <svg className={styles.donut} viewBox="0 0 120 120" aria-hidden="true">
        <circle cx="60" cy="60" r={radius} className={styles.donutTrack} />
        {arcs.map((arc) => arc.length > 0 ? <circle key={slices[arc.index].key} cx="60" cy="60" r={radius} className={styles.donutArc} data-slot={slotFor(slices[arc.index], arc.index)} data-dim={active !== null && active !== arc.index} strokeDasharray={`${arc.length} ${circumference - arc.length}`} strokeDashoffset={-arc.start} transform="rotate(-90 60 60)" onMouseEnter={() => setActive(arc.index)} /> : null)}
        <text x="60" y={focus ? 57 : 60} textAnchor="middle" className={styles.donutValue}>{focus ? `${percent(focus.value)}%` : total.toLocaleString("en-IN")}</text>
        <text x="60" y={focus ? 72 : 75} textAnchor="middle" className={styles.donutLabel}>{focus ? truncate(focus.label, 14) : "ideas"}</text>
      </svg>
      <ul className={styles.donutLegend}>
        {slices.map((slice, index) => <li key={slice.key} data-active={active === index} tabIndex={0} onMouseEnter={() => setActive(index)} onFocus={() => setActive(index)} onBlur={() => setActive(null)}>
          <i data-slot={slotFor(slice, index)} aria-hidden="true" /><span>{slice.label}</span><b>{slice.value.toLocaleString("en-IN")}</b><small>{percent(slice.value)}%</small>
        </li>)}
      </ul>
      <table className={styles.srOnly}><caption>{title}</caption><thead><tr><th>Group</th><th>Ideas</th><th>Share</th></tr></thead><tbody>{slices.map((slice) => <tr key={slice.key}><td>{slice.label}</td><td>{slice.value}</td><td>{percent(slice.value)}%</td></tr>)}</tbody></table>
    </div> : <p className={styles.empty}>{empty}</p>}
  </figure>;
}

// "Other" is always the neutral slot, so a real category never borrows its grey.
function slotFor(slice: Slice, index: number) { return slice.key === "other" ? "other" : String((index % 6) + 1); }
function truncate(value: string, length: number) { return value.length > length ? `${value.slice(0, length - 1)}…` : value; }

function SavingsChart({ months }: { months: Dashboard["savings_months"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...months.flatMap((month) => [Number(month.plan), Number(month.actual)]));
  const totalPlan = months.reduce((sum, month) => sum + Number(month.plan), 0);
  const totalActual = months.reduce((sum, month) => sum + Number(month.actual), 0);
  const active = hover !== null ? months[hover] : null;
  return <figure className={styles.panel}>
    <figcaption><strong>Savings: plan vs actual</strong><span>{lakhs(totalActual)} of {lakhs(totalPlan)} planned, by month (₹ lakhs)</span></figcaption>
    <ul className={styles.legend} aria-hidden="true"><li data-series="plan">Plan</li><li data-series="actual">Actual</li></ul>
    {totalPlan || totalActual ? <div className={styles.columns} onMouseLeave={() => setHover(null)}>
      {months.map((month, index) => <button key={month.month} type="button" className={styles.column} data-active={hover === index} onMouseEnter={() => setHover(index)} onFocus={() => setHover(index)} aria-label={`${monthLabel(month.month)}: plan ${lakhs(month.plan)}, actual ${lakhs(month.actual)}`}>
        <span className={styles.bars}><i data-series="plan" style={{ height: `${(Number(month.plan) / max) * 100}%` }} /><i data-series="actual" style={{ height: `${(Number(month.actual) / max) * 100}%` }} /></span>
        <small>{monthLabel(month.month).slice(0, 3)}</small>
      </button>)}
      {active ? <div className={styles.tooltip} role="status" style={{ left: `${((hover ?? 0) + .5) / months.length * 100}%` }}><strong>{monthLabel(active.month)}</strong><span>Plan {lakhs(active.plan)}</span><span>Actual {lakhs(active.actual)}</span></div> : null}
    </div> : <p className={styles.empty}>Monthly savings appear once projects start recording benefits.</p>}
    <table className={styles.srOnly}><caption>Savings plan and actual by month, ₹ lakhs</caption><thead><tr><th>Month</th><th>Plan</th><th>Actual</th></tr></thead><tbody>{months.map((month) => <tr key={month.month}><td>{monthLabel(month.month)}</td><td>{month.plan}</td><td>{month.actual}</td></tr>)}</tbody></table>
  </figure>;
}

function BarList({ title, subtitle, rows, empty }: { title: string; subtitle: string; rows: Array<{ key: string; label: string; value: number; note?: string; display?: string }>; empty: string }) {
  const max = Math.max(1, ...rows.map((row) => row.value));
  return <figure className={styles.panel}>
    <figcaption><strong>{title}</strong><span>{subtitle}</span></figcaption>
    {rows.some((row) => row.value > 0) ? <ul className={styles.barList}>{rows.map((row) => <li key={row.key} title={`${row.label}: ${row.display ?? row.value}`}>
      <span className={styles.barLabel}>{row.label}</span>
      <span className={styles.track}><i style={{ width: `${Math.max(row.value ? 3 : 0, (row.value / max) * 100)}%` }} /></span>
      <span className={styles.barValue}>{row.display ?? row.value}{row.note ? <small>{row.note}</small> : null}</span>
    </li>)}</ul> : <p className={styles.empty}>{empty}</p>}
  </figure>;
}

/** Site performance, top contributors and the latest ideas, side by side. */
function DashboardPeople({ board, recent }: { board: Board | null; recent: RecentIdea[] }) {
  const money = Boolean(board?.shows_savings);
  const sites = (board?.sites ?? []).slice(0, 5);
  const people = (board?.employees ?? []).slice(0, 5);
  return <>
    <BarList title="Site performance" subtitle={money ? "Savings this year" : "Ideas this year"} rows={sites.map((site) => ({ key: site.key, label: site.name, value: money ? Number(site.savings ?? 0) : site.submitted, display: money ? lakhs(site.savings ?? 0) : String(site.submitted), note: site.implemented ? `${site.implemented} implemented` : undefined }))} empty="Site results appear as ideas are submitted." />
    <figure className={styles.panel}>
      <figcaption><strong>Top contributors</strong><span><Link href="/leaderboard">Full leaderboard <ArrowRight size={13} aria-hidden="true" /></Link></span></figcaption>
      {people.length ? <ol className={styles.people}>{people.map((person, index) => <li key={person.key} data-me={person.is_me}>
        <span aria-hidden="true">{index === 0 ? <Trophy size={13} /> : index + 1}</span><b><PersonLink userId={person.key}>{person.name}</PersonLink>{person.is_me ? <em>You</em> : null}</b>
        <small>{person.submitted} idea{person.submitted === 1 ? "" : "s"}{money && person.savings ? ` · ${lakhs(person.savings)}` : ""}</small>
      </li>)}</ol> : <p className={styles.empty}>Be the first to share an idea this year.</p>}
    </figure>
    <figure className={styles.panel} data-wide="true">
      <figcaption><strong>Recent ideas</strong><span><Link href="/ideas">Idea Bank <ArrowRight size={13} aria-hidden="true" /></Link></span></figcaption>
      {recent.length ? <ul className={styles.recent}>{recent.map((idea) => <li key={idea.id}><Link href={`/ideas/${idea.id}`}><b>{idea.title}</b><small>{idea.reference} · {idea.idea_type === "project" ? "Project" : "Kaizen"}{idea.category ? ` · ${idea.category}` : ""}</small></Link></li>)}</ul> : <p className={styles.empty}><Building2 size={15} aria-hidden="true" /> No shared ideas yet.</p>}
    </figure>
  </>;
}

// Dashboard money is in ₹ lakhs, as on the leaderboard; show crores past 100 L.
function lakhs(value: string | number) { const number = Number(value); return number >= 100 ? `₹${(number / 100).toFixed(2)} Cr` : `₹${number.toFixed(number >= 10 ? 1 : 2)} L`; }
function monthLabel(value: string) { return new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric" }).format(new Date(`${value}-01T00:00:00`)); }

export type DashboardFilter = { financial_year?: number; site_id?: string; month?: string };

/** Site, financial year and month for the organisation dashboard. */
export function DashboardFilters({ dashboard, value, onChange }: { dashboard: Dashboard; value: DashboardFilter; onChange: (value: DashboardFilter) => void }) {
  const years = dashboard.financial_years?.length ? dashboard.financial_years : [dashboard.financial_year];
  return <div className={styles.filters} role="group" aria-label="Dashboard filters">
    {dashboard.sites?.length ? <label><span>Site</span><select value={value.site_id ?? ""} onChange={(event) => onChange({ ...value, site_id: event.target.value || undefined })}>
      <option value="">All sites</option>
      {dashboard.sites.map((site) => <option key={site.id} value={site.id}>{site.name}</option>)}
    </select></label> : null}
    <label><span>Financial year</span><select value={value.financial_year ?? dashboard.financial_year} onChange={(event) => onChange({ ...value, financial_year: Number(event.target.value), month: undefined })}>
      {years.map((year) => <option key={year} value={year}>FY {year}–{String(year + 1).slice(-2)}</option>)}
    </select></label>
    <label><span>Month</span><select value={value.month ?? ""} onChange={(event) => onChange({ ...value, month: event.target.value || undefined })}>
      <option value="">Whole year</option>
      {(dashboard.months ?? []).map((month) => <option key={month} value={month}>{new Intl.DateTimeFormat("en-IN", { month: "short", year: "numeric" }).format(new Date(`${month}-01T00:00:00`))}</option>)}
    </select></label>
  </div>;
}
