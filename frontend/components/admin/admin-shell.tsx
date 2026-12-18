"use client";

import type { ReactNode } from "react";
import { AppSidebar, type AppRoute } from "@/components/app/app-sidebar";
import { FlashToast } from "@/components/ui/flash-toast";
import { TenantLink as Link } from "@/components/app/tenant-link";
import { adminBreadcrumb, adminPageOf, isAdminRoute } from "./admin-nav";
import type { SessionIdentity } from "@/lib/api";
import styles from "./admin-shell.module.css";

type AppFrameProps = {
  session: SessionIdentity;
  active: AppRoute;
  children: ReactNode;
};

/** Sidebar plus a single main column. Pages that compose their own heading (Home) use this directly. */
export function AppFrame({ session, active, children }: AppFrameProps) {
  return (
    <div className={styles.app} data-area={isAdminRoute(active) ? "admin" : "workspace"}>
      <AppSidebar session={session} active={active} />
      <main className={styles.main} id="main-content">{children}</main>
      <FlashToast />
    </div>
  );
}

type AdminShellProps = AppFrameProps & {
  /** Area label above the title. Administration pages show their breadcrumb instead. */
  eyebrow?: ReactNode;
  title: string;
  description?: string;
  actions?: ReactNode;
};

/** Focused page: one heading, one line of purpose, and the page's own actions. Global navigation lives in the sidebar. */
export function AdminShell({ session, active, eyebrow, title, description, actions, children }: AdminShellProps) {
  // A tab of a merged administration page: the page's name is the heading, the tabs sit under it.
  const tabbed = isAdminRoute(active) ? adminPageOf(active)?.page : undefined;
  const tabs = tabbed?.tabs;
  return (
    <AppFrame session={session} active={active}>
      <header className={styles.pageHeader}>
        <div>
          {/* Administration has real depth, so it shows a breadcrumb; workspace pages are one level
              below the top bar, which already marks where you are. */}
          {isAdminRoute(active)
            ? <nav className={styles.breadcrumb} aria-label="Breadcrumb"><ol>{adminBreadcrumb(active).map((crumb) => <li key={crumb}>{crumb}</li>)}</ol></nav>
            : eyebrow ? <p>{eyebrow}</p> : null}
          <h1>{tabs ? tabbed.label : title}</h1>
          {description ? <span>{description}</span> : null}
        </div>
        {actions ? <div className={styles.pageActions}>{actions}</div> : null}
        {tabs ? <nav className={styles.pageTabs} aria-label={`${tabbed.label} sections`}>
          {tabs.map((tab) => <Link key={tab.route} href={tab.href} aria-current={tab.route === active ? "page" : undefined}>{tab.label}</Link>)}
        </nav> : null}
      </header>
      {children}
    </AppFrame>
  );
}
