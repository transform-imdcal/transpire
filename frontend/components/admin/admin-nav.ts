import { Bell, Building2, Eye, GraduationCap, FileClock, GitBranch, KeyRound, Layers3, MapPin, Users, type LucideIcon } from "lucide-react";
import type { SessionIdentity } from "@/lib/api";
import { isWorkspaceAdmin, isWorkspaceOwner } from "@/lib/roles";

export type AdminRoute = "sites" | "departments" | "categories" | "capex_subtypes" | "workflow" | "department_heads" | "notification_centre" | "approver_groups" | "idea_bank_policy" | "charter_defaults" | "attachments" | "people" | "hr_directory" | "sign_in" | "audit_log" | "tenants" | "learning_media";

/** One tab of a page; every tab keeps its own address so links and bookmarks stay valid. */
export type AdminTab = { route: AdminRoute; href: string; label: string };
/** `ownerOnly` pages are limited to Workspace Owners (sign-in and security). A page with `tabs`
 *  opens on its first tab; `route`/`href` are that tab's. */
export type AdminPage = { route: AdminRoute; href: string; label: string; Icon: LucideIcon; ownerOnly?: boolean; tabs?: AdminTab[] };
export type AdminGroup = { label: string; pages: AdminPage[]; platform?: boolean };

function tabbed(label: string, Icon: LucideIcon, tabs: AdminTab[]): AdminPage {
  return { route: tabs[0].route, href: tabs[0].href, label, Icon, tabs };
}

/** The administration information architecture: related registers and policies share a page,
 *  one tab each. */
export const adminGroups: AdminGroup[] = [
  { label: "Organisation", pages: [
    tabbed("Sites & departments", MapPin, [
      { route: "sites", href: "/admin/sites", label: "Sites" },
      { route: "departments", href: "/admin/departments", label: "Departments" },
    ]),
  ] },
  { label: "Ideas", pages: [
    tabbed("Idea form", Layers3, [
      { route: "categories", href: "/admin/categories", label: "Categories" },
      { route: "capex_subtypes", href: "/admin/capex-sub-categories", label: "CAPEX sub-categories" },
      { route: "attachments", href: "/admin/attachments", label: "Attachments" },
    ]),
    tabbed("Idea sharing & defaults", Eye, [
      { route: "idea_bank_policy", href: "/admin/idea-bank-visibility", label: "Idea Bank visibility" },
      { route: "charter_defaults", href: "/admin/charter-defaults", label: "Charter defaults" },
    ]),
  ] },
  { label: "Governance", pages: [
    tabbed("Approvals", GitBranch, [
      { route: "workflow", href: "/admin/approval-workflow", label: "Workflow" },
      { route: "approver_groups", href: "/admin/user-groups", label: "User groups" },
      { route: "department_heads", href: "/admin/department-heads", label: "Department heads" },
    ]),
    { route: "notification_centre", href: "/admin/notifications", label: "Notifications", Icon: Bell },
    { route: "learning_media", href: "/admin/learning-media", label: "Learning Center", Icon: GraduationCap },
  ] },
  { label: "Access", pages: [
    tabbed("People", Users, [
      { route: "people", href: "/admin/people", label: "Members" },
      { route: "hr_directory", href: "/admin/hr-directory", label: "HR directory" },
    ]),
    { route: "sign_in", href: "/admin/sign-in", label: "Microsoft sign-in", Icon: KeyRound, ownerOnly: true },
    { route: "audit_log", href: "/admin/audit-log", label: "Audit log", Icon: FileClock },
  ] },
  { label: "Platform", platform: true, pages: [
    { route: "tenants", href: "/admin/tenants", label: "Tenants", Icon: Building2 },
  ] },
];

const pageRoutes = (page: AdminPage) => page.tabs?.map((tab) => tab.route) ?? [page.route];

export const isAdminRoute = (route: string): route is AdminRoute => adminGroups.some((group) => group.pages.some((page) => pageRoutes(page).includes(route as AdminRoute)));

/** The page a route belongs to (a tab's page, or the page itself). */
export function adminPageOf(route: AdminRoute): { group: AdminGroup; page: AdminPage } | null {
  for (const group of adminGroups) {
    const page = group.pages.find((candidate) => pageRoutes(candidate).includes(route));
    if (page) return { group, page };
  }
  return null;
}

export const isActivePage = (page: AdminPage, active: string) => pageRoutes(page).includes(active as AdminRoute);

export function visibleAdminGroups(session: SessionIdentity) {
  const tenantAdmin = isWorkspaceAdmin(session.roles);
  const owner = isWorkspaceOwner(session.roles);
  return adminGroups
    .filter((group) => group.platform ? session.user.is_platform_admin : tenantAdmin)
    .map((group) => ({ ...group, pages: group.pages.filter((page) => !page.ownerOnly || owner) }))
    .filter((group) => group.pages.length > 0);
}

/** First admin page this person can open; null when they have no administration access. */
export function adminHome(session: SessionIdentity) {
  return visibleAdminGroups(session)[0]?.pages[0]?.href ?? null;
}

export function adminBreadcrumb(route: AdminRoute) {
  const found = adminPageOf(route);
  return found ? ["Administration", found.group.label, found.page.label] : ["Administration"];
}
