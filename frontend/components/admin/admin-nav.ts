import { Bell, Building2, Eye, GraduationCap, UserCog, Paperclip, FileClock, FolderSync, GitBranch, KeyRound, Layers3, MapPin, Network, Users, UsersRound, Factory, type LucideIcon } from "lucide-react";
import type { SessionIdentity } from "@/lib/api";
import { isWorkspaceAdmin, isWorkspaceOwner } from "@/lib/roles";

export type AdminRoute = "sites" | "departments" | "categories" | "capex_subtypes" | "workflow" | "notification_centre" | "approver_groups" | "idea_bank_policy" | "charter_defaults" | "attachments" | "people" | "hr_directory" | "sign_in" | "audit_log" | "tenants" | "learning_media";

/** `ownerOnly` pages are limited to Workspace Owners (sign-in and security). */
export type AdminPage = { route: AdminRoute; href: string; label: string; Icon: LucideIcon; ownerOnly?: boolean };
export type AdminGroup = { label: string; pages: AdminPage[]; platform?: boolean };

/** The administration information architecture: one page per register or policy. */
export const adminGroups: AdminGroup[] = [
  { label: "Organisation", pages: [
    { route: "sites", href: "/admin/sites", label: "Sites", Icon: MapPin },
    { route: "departments", href: "/admin/departments", label: "Departments", Icon: Network },
  ] },
  { label: "Idea setup", pages: [
    { route: "categories", href: "/admin/categories", label: "Categories", Icon: Layers3 },
    { route: "capex_subtypes", href: "/admin/capex-sub-categories", label: "CAPEX sub-categories", Icon: Factory },
    { route: "attachments", href: "/admin/attachments", label: "Attachments", Icon: Paperclip },
  ] },
  { label: "Governance", pages: [
    { route: "workflow", href: "/admin/approval-workflow", label: "Approval workflow", Icon: GitBranch },
    { route: "approver_groups", href: "/admin/user-groups", label: "User groups", Icon: UsersRound },
    { route: "notification_centre", href: "/admin/notifications", label: "Notifications", Icon: Bell },
    { route: "idea_bank_policy", href: "/admin/idea-bank-visibility", label: "Idea Bank visibility", Icon: Eye },
    { route: "charter_defaults", href: "/admin/charter-defaults", label: "Charter defaults", Icon: UserCog },
    { route: "learning_media", href: "/admin/learning-media", label: "Learning Center", Icon: GraduationCap },
  ] },
  { label: "Access", pages: [
    { route: "people", href: "/admin/people", label: "People", Icon: Users },
    { route: "hr_directory", href: "/admin/hr-directory", label: "HR directory", Icon: FolderSync },
    { route: "sign_in", href: "/admin/sign-in", label: "Microsoft sign-in", Icon: KeyRound, ownerOnly: true },
    { route: "audit_log", href: "/admin/audit-log", label: "Audit log", Icon: FileClock },
  ] },
  { label: "Platform", platform: true, pages: [
    { route: "tenants", href: "/admin/tenants", label: "Tenants", Icon: Building2 },
  ] },
];

export const isAdminRoute = (route: string): route is AdminRoute => adminGroups.some((group) => group.pages.some((page) => page.route === route));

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
  const group = adminGroups.find((candidate) => candidate.pages.some((page) => page.route === route));
  const page = group?.pages.find((candidate) => candidate.route === route);
  return group && page ? ["Administration", group.label, page.label] : ["Administration"];
}
