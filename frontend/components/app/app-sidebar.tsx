"use client";

import { ArrowLeft, Bell, ChevronsUpDown, Compass, FileClock, FileText, FolderKanban, GraduationCap, Home, Inbox, ListFilter, LogOut, Menu, PanelLeftClose, PanelLeftOpen, Pencil, Plus, Settings2, Trophy, X } from "lucide-react";
import Image from "next/image";
import { BetaTag } from "@/components/ui/beta-tag";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { currentTenantPath } from "@/lib/tenant-routing";
import { apiRequest, type SessionIdentity } from "@/lib/api";
import { adminHome, isActivePage, isAdminRoute, visibleAdminGroups, type AdminRoute } from "@/components/admin/admin-nav";
import { canContribute, isWorkspaceAdmin } from "@/lib/roles";
import { GuidedTour, startTour, useTour } from "@/components/ui/guided-tour";
import { platformTourSteps, PLATFORM_TOUR_VERSION } from "./platform-tour";
import { useApprovalCount } from "./use-approval-count";
import { ProfileAvatar } from "./profile-avatar";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import styles from "./app-sidebar.module.css";

export type AppRoute = "home" | "submit" | "ideas" | "charters" | "projects" | "leaderboard" | "learn" | "profile" | "notifications" | "people" | AdminRoute;

type Workspace = { id: string; slug: string; name: string };

/**
 * Collapse state lives for the page load: every fresh load opens the menu, and once someone picks a
 * destination it folds to icons so the page gets the room. The toggle button reopens it.
 */
let navCollapsed = false;

type Tip = { label: string; top: number; left: number };

/**
 * Application navigation: a labelled sidebar that opens with every page load on desktop. Choosing a
 * destination folds it to icons; the toggle button opens it again. Below 64rem it becomes a drawer
 * behind a top bar.
 */
export function AppSidebar({ session, active }: { session: SessionIdentity; active: AppRoute }) {
  const approvalCount = useApprovalCount();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [collapsed, setCollapsedState] = useState(navCollapsed);
  const [tip, setTip] = useState<Tip | null>(null);
  const setCollapsed = (next: boolean) => { navCollapsed = next; setCollapsedState(next); setTip(null); };
  const closeButton = useRef<HTMLButtonElement>(null);
  const adminMode = isAdminRoute(active);
  const adminHref = adminHome(session);
  const contributor = canContribute(session.roles);
  // The submit form runs its own tour, so the platform tour never opens on top of it.
  const tour = useTour("platform", PLATFORM_TOUR_VERSION, !adminMode && active !== "submit");

  // The page layout reads this to leave room for the sidebar's current width.
  useEffect(() => {
    document.documentElement.dataset.nav = collapsed ? "collapsed" : "open";
  }, [collapsed]);

  // Icon-only labels show at once (a native title waits ~1s), and outside the sidebar's scroll clip.
  const showTip = (target: EventTarget | null) => {
    if (!collapsed || !window.matchMedia("(min-width: 64rem)").matches) return;
    const element = (target as HTMLElement | null)?.closest<HTMLElement>("[data-tip]");
    if (!element) { setTip(null); return; }
    const rect = element.getBoundingClientRect();
    setTip({ label: element.dataset.tip ?? "", top: rect.top + rect.height / 2, left: rect.right + 10 });
  };

  useEffect(() => {
    if (!drawerOpen) return;
    closeButton.current?.focus();
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === "Escape") setDrawerOpen(false); };
    window.addEventListener("keydown", onKeyDown);
    return () => { document.body.style.overflow = previousOverflow; window.removeEventListener("keydown", onKeyDown); };
  }, [drawerOpen]);

  const badge = approvalCount ? <span className={styles.badge} aria-hidden="true">{approvalCount > 99 ? "99+" : approvalCount}</span> : null;
  const inboxLabel = approvalCount ? `Inbox, ${approvalCount} need your action` : "Inbox";
  const workspaceLinks = [
    { route: "home", href: "/home", label: "Home", Icon: Home, tour: "nav-home" },
    { route: "ideas", href: "/ideas", label: "Idea Bank", Icon: ListFilter, tour: "nav-ideas" },
    { route: "charters", href: "/charters", label: "Charters", Icon: FileText, tour: "nav-charters" },
    { route: "projects", href: "/projects", label: "Projects", Icon: FolderKanban, tour: "nav-projects" },
    { route: "leaderboard", href: "/leaderboard", label: "Leaderboard", Icon: Trophy, tour: "nav-leaderboard" },
  ] as const;

  return <>
    <button type="button" className={styles.backdrop} data-open={drawerOpen} onClick={() => setDrawerOpen(false)} aria-label="Close navigation" tabIndex={drawerOpen ? 0 : -1} />
    <aside className={styles.sidebar} id="app-sidebar" data-open={drawerOpen} data-collapsed={collapsed} aria-label="Application" onClick={(event) => { if ((event.target as HTMLElement).closest("a")) { setDrawerOpen(false); if (!navCollapsed) setCollapsed(true); } }} onPointerOver={(event) => showTip(event.target)} onPointerLeave={() => setTip(null)} onFocus={(event) => showTip(event.target)} onBlur={() => setTip(null)}>
      <div className={styles.top}>
        <Link className={styles.logo} href="/home" aria-label="TRANSPIRE home">
          <Image className={styles.logoFull} src="/brand/transpire-logo.png" alt="" width={1400} height={371} priority />
          <Image className={styles.logoMark} src="/brand/transpire-icon-192.png" alt="" width={192} height={192} />
        </Link>
        <button ref={closeButton} type="button" className={`${styles.iconButton} ${styles.drawerClose}`} onClick={() => setDrawerOpen(false)} aria-label="Close navigation"><X size={20} aria-hidden="true" /></button>
      </div>

      {adminMode ? <>
        <Link className={styles.back} href="/home" aria-label="Back to workspace" data-tip="Back to workspace"><ArrowLeft size={18} aria-hidden="true" /><span>Back to workspace</span></Link>
        <nav className={styles.nav} aria-label="Administration">
          {visibleAdminGroups(session).map((group) => <NavGroup key={group.label} label={group.label}>
            {group.pages.map((page) => <NavItem key={page.route} href={page.href} icon={<page.Icon size={18} />} label={page.label} active={isActivePage(page, active)} />)}
          </NavGroup>)}
        </nav>
      </> : <>
        {contributor ? <Link className={styles.submit} data-tour="nav-submit" href="/ideas/new/v2" data-active={active === "submit"} aria-label="Submit an idea" data-tip="Submit an idea"><Plus size={18} aria-hidden="true" /><span>Submit an idea</span></Link> : null}
        <nav className={styles.nav} aria-label="Primary">
          <NavGroup label="Workspace">
            {workspaceLinks.map(({ route, href, label, Icon, tour: target }) => <NavItem key={route} href={href} icon={<Icon size={18} />} label={label} tour={target} active={active === route} />)}
            <NavItem href="/notifications" icon={<Inbox size={18} />} label="Inbox" tour="nav-inbox" active={active === "notifications"} badge={badge} ariaLabel={approvalCount ? inboxLabel : undefined} />
          </NavGroup>
          {adminHref ? <NavGroup label="Manage"><NavItem href={adminHref} icon={<Settings2 size={18} />} label="Administration" tour="nav-admin" active={false} /></NavGroup> : null}
          <NavGroup label="Help"><NavItem href="/learn" icon={<GraduationCap size={18} />} label="Learning Center" tour="nav-learn" active={active === "learn"} /></NavGroup>
        </nav>
      </>}

      <div className={styles.foot}>
        <AccountMenu session={session} active={active === "profile"} placement="sidebar" />
        <button type="button" className={styles.collapse} onClick={() => setCollapsed(!collapsed)} aria-pressed={collapsed} aria-label={collapsed ? "Expand menu" : "Collapse menu"} data-tip={collapsed ? "Expand menu" : "Collapse menu"}>
          {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}<span>{collapsed ? "Expand menu" : "Collapse menu"}</span>
        </button>
      </div>
    </aside>

    <ThemeToggle placement="corner" />
    {tip ? <span className={styles.tip} role="tooltip" style={{ top: tip.top, left: tip.left }}>{tip.label}</span> : null}

    <header className={styles.topbar}>
      <button type="button" className={styles.iconButton} onClick={() => setDrawerOpen(true)} aria-label="Open navigation" aria-expanded={drawerOpen} aria-controls="app-sidebar"><Menu size={20} aria-hidden="true" /></button>
      <Link className={styles.topLogo} href="/home" aria-label="TRANSPIRE home"><Image src="/brand/transpire-logo.png" alt="TRANSPIRE" width={1400} height={371} priority /><BetaTag /></Link>
      <div className={styles.topActions}>
        <ThemeToggle />
        <Link className={styles.iconButton} href="/notifications" aria-label={inboxLabel}><Bell size={19} aria-hidden="true" />{badge}</Link>
        <AccountMenu session={session} active={active === "profile"} placement="bar" />
      </div>
    </header>
    <GuidedTour open={tour.open} onClose={tour.close} label="TRANSPIRE tour" steps={platformTourSteps({ workspaceName: session.tenant.name, canSubmit: contributor, hasAdministration: Boolean(adminHref) })} />
  </>;
}

function NavGroup({ label, children }: { label: string; children: ReactNode }) {
  return <div className={styles.group}><p>{label}</p><ul>{children}</ul></div>;
}

function NavItem({ href, icon, label, active, badge, ariaLabel, tour }: { href: string; icon: ReactNode; label: string; active: boolean; badge?: ReactNode; ariaLabel?: string; tour?: string }) {
  return <li data-tour={tour}>
    <Link className={styles.item} href={href} data-active={active} aria-current={active ? "page" : undefined} aria-label={ariaLabel} data-tip={label}>
      <span className={styles.itemIcon} aria-hidden="true">{icon}</span><span className={styles.itemLabel}>{label}</span>{badge}
    </Link>
  </li>;
}

function AccountMenu({ session, active, placement }: { session: SessionIdentity; active: boolean; placement: "sidebar" | "bar" }) {
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const firstItem = useRef<HTMLAnchorElement>(null);
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [nameOverride, setNameOverride] = useState<{ userId: string; displayName: string } | null>(null);
  const displayName = nameOverride?.userId === session.user.id ? nameOverride.displayName : session.user.display_name;
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);

  useEffect(() => {
    const updateName = (event: Event) => setNameOverride({ userId: session.user.id, displayName: (event as CustomEvent<{ displayName: string }>).detail.displayName });
    window.addEventListener("transpire:profile-updated", updateName);
    return () => window.removeEventListener("transpire:profile-updated", updateName);
  }, [session.user.id]);

  useEffect(() => {
    if (!open) return;
    if (!workspaces.length) {
      void apiRequest("/auth/workspaces")
        .then(async (response) => response.ok ? await response.json() as Workspace[] : [])
        .then(setWorkspaces)
        .catch(() => undefined);
    }
    firstItem.current?.focus();
    const close = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { event.stopPropagation(); setOpen(false); trigger.current?.focus(); } };
    document.addEventListener("pointerdown", close);
    window.addEventListener("keydown", escape, true);
    return () => { document.removeEventListener("pointerdown", close); window.removeEventListener("keydown", escape, true); };
  }, [open, workspaces.length]);

  const signOut = async () => {
    setSigningOut(true);
    try { await apiRequest("/auth/logout", { method: "POST" }); }
    // A full page load, not a client-side route change: nothing held in memory for this account
    // (photo, name, cached lists) may carry over to whoever signs in next.
    finally { window.location.replace(currentTenantPath("/sign-in")); }
  };

  return <div className={styles.account} data-placement={placement} ref={root}>
    <button ref={trigger} type="button" data-tour={placement === "sidebar" ? "account" : undefined} className={styles.accountTrigger} data-active={active} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((current) => !current)} data-tip={displayName}>
      <ProfileAvatar name={displayName} userId={session.user.id} />
      <span className={styles.accountText}><strong>{displayName}</strong><small>{session.user.email}</small></span>
      <ChevronsUpDown className={styles.accountChevron} size={15} aria-hidden="true" />
    </button>
    <div className={styles.menu} role="menu" data-open={open}>
      <Link ref={firstItem} href="/profile" role="menuitem" onClick={() => setOpen(false)}><Pencil size={15} aria-hidden="true" />Edit profile</Link>
      <Link href={isWorkspaceAdmin(session.roles) ? "/admin/audit-log" : "/profile#audit-log"} role="menuitem" onClick={() => setOpen(false)}><FileClock size={15} aria-hidden="true" />{isWorkspaceAdmin(session.roles) ? "Audit log" : "Your activity"}</Link>
      <button type="button" role="menuitem" onClick={() => { setOpen(false); startTour("platform"); }}><Compass size={15} aria-hidden="true" />Take the tour</button>
      {workspaces.length > 1 ? <div className={styles.workspaces}>
        <span>Switch organisation</span>
        {workspaces.map((workspace) => workspace.id === session.tenant.id
          ? <strong key={workspace.id}>{workspace.name}<small>Current</small></strong>
          : <a key={workspace.id} role="menuitem" href={`/t/${encodeURIComponent(workspace.slug)}/sign-in`}>{workspace.name}</a>)}
      </div> : null}
      <button type="button" role="menuitem" onClick={() => void signOut()} disabled={signingOut}><LogOut size={15} aria-hidden="true" />{signingOut ? "Signing out" : "Sign out"}</button>
    </div>
  </div>;
}
