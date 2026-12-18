"""The HR directory drives Sites, Departments and people's profiles.

Every location and department in the HR files becomes a configured Site or Department (made
on the fly, marked ``guidance.source == "hr"`` with the HR text kept in ``guidance.hr_name``
so an administrator may rename it for display without breaking the match). A department is
placed at the sites where HR has people in it.

A member linked to a current HR record gets their name, site and department from that record;
those profile fields are read-only for them (see ``profiles.controllers``). Members with no HR
record keep editing their own.
"""

import re
import uuid
from dataclasses import dataclass, field

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.models import ConfigurationItem, DepartmentSite
from app.domains.configuration.org import (
    OrgCatalog,
    load_org_catalog,
    match_org,
    site_matcher,
)
from app.domains.directory.models import DirectoryEmployee
from app.domains.ideas.models import Idea, ProjectCharter
from app.domains.ideas.reference import default_short_code
from app.domains.identity.models import Membership, User


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


def _clean(value: str) -> str:
    return " ".join(value.split())


def _code(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", name.casefold()).strip("_")[:70] or "hr"
    code, n = base, 2
    while code in taken:
        code, n = f"{base}_{n}", n + 1
    taken.add(code)
    return code


@dataclass
class OrgChanges:
    sites_added: list[str] = field(default_factory=list)
    departments_added: list[str] = field(default_factory=list)
    departments_extended: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.sites_added or self.departments_added or self.departments_extended)

    def as_dict(self) -> dict[str, list[str]]:
        return {
            "sites_added": self.sites_added,
            "departments_added": self.departments_added,
            "departments_extended": self.departments_extended,
        }


async def ensure_org_from_directory(session: AsyncSession, tenant_id: uuid.UUID) -> OrgChanges:
    """Create the Sites and Departments that current HR records name and that don't exist yet.

    Items an administrator deactivated are matched but never reactivated or duplicated. A
    location that fits a site's HR names or patterns (``neou_*``) goes to that site, so no new
    site appears for it.
    """
    records = (
        await session.scalars(
            select(DirectoryEmployee).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.status == "active"
            )
        )
    ).all()
    items = (
        await session.scalars(
            select(ConfigurationItem).where(
                ConfigurationItem.tenant_id == tenant_id,
                ConfigurationItem.kind.in_(("site", "department")),
            )
        )
    ).all()
    codes: dict[str, set[str]] = {"site": set(), "department": set()}
    short_codes = {item.short_code for item in items if item.kind == "site" and item.short_code}
    # An active site wins over an inactive one with the same name.
    sites = site_matcher(items, active_only=False)
    by_id = {item.id: item for item in items}
    departments: dict[str, list[ConfigurationItem]] = {}
    for item in items:
        codes[item.kind].add(item.code)
        if item.kind == "department":
            names = {_key(item.name), _key(str(item.guidance.get("hr_name") or ""))} - {""}
            for name in names:
                departments.setdefault(name, []).append(item)
    scopes: dict[uuid.UUID, set[uuid.UUID]] = {}
    for department_id, site_id in (
        await session.execute(
            select(DepartmentSite.department_id, DepartmentSite.site_id).where(
                DepartmentSite.tenant_id == tenant_id
            )
        )
    ).all():
        scopes.setdefault(department_id, set()).add(site_id)

    changes = OrgChanges()
    # Where HR has each department: department key -> (HR text, site ids, someone without a site)
    placed: dict[str, tuple[str, set[uuid.UUID], bool]] = {}
    for record in sorted(records, key=lambda item: item.employee_id):
        location = _clean(record.location)
        site: ConfigurationItem | None = None
        if location:
            site_id = sites.match(location)
            site = by_id.get(site_id) if site_id else None
            if site is None:
                site = ConfigurationItem(
                    id=uuid.uuid4(),
                    tenant_id=tenant_id,
                    kind="site",
                    code=_code(location, codes["site"]),
                    short_code=default_short_code(location, short_codes),
                    name=location[:160],
                    is_active=True,
                    applies_to_all_sites=False,
                    sort_order=0,
                    guidance={"source": "hr", "hr_name": location},
                    hr_names=[location],
                )
                session.add(site)
                sites.add(site, (1,))
                by_id[site.id] = site
                changes.sites_added.append(site.name)
        department = _clean(record.effective_department)
        if department:
            # The first spelling seen (by employee ID) names a new department.
            first, at, unplaced = placed.get(_key(department), (department, set(), False))
            if site is not None and site.is_active:
                at.add(site.id)
            placed[_key(department)] = (first, at, unplaced or site is None)

    for key, (name, at, _unplaced) in placed.items():
        candidates = departments.get(key, [])
        if not candidates:
            item = ConfigurationItem(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                kind="department",
                code=_code(name, codes["department"]),
                name=name[:160],
                is_active=True,
                # Nobody in it has a site: offer it everywhere rather than nowhere.
                applies_to_all_sites=not at,
                sort_order=0,
                guidance={"source": "hr", "hr_name": name},
            )
            session.add(item)
            departments[key] = [item]
            scopes[item.id] = set()
            changes.departments_added.append(item.name)
            candidates = [item]
        active = [item for item in candidates if item.is_active]
        if not active or any(item.applies_to_all_sites for item in active):
            continue
        covered = set().union(*(scopes.get(item.id, set()) for item in active))
        missing = at - covered
        if not missing:
            continue
        target = active[0]
        await session.flush()
        for site_id in sorted(missing, key=str):
            session.add(
                DepartmentSite(tenant_id=tenant_id, department_id=target.id, site_id=site_id)
            )
            scopes.setdefault(target.id, set()).add(site_id)
        if target.name not in changes.departments_added:
            changes.departments_extended.append(target.name)
    await session.flush()
    return changes


def has_own_name(record: DirectoryEmployee) -> bool:
    """Whether the HR row carries the person's own name (not a fallback from email/RM column)."""
    return bool(record.first_name.strip() or record.last_name.strip())


def apply_record_to_member(
    catalog: OrgCatalog, record: DirectoryEmployee, membership: Membership, user: User
) -> bool:
    """Copy name, site and department from a current HR record onto the linked member."""
    changed = False
    if has_own_name(record) and record.display_name and user.display_name != record.display_name:
        user.display_name = record.display_name
        changed = True
    site_id, department_id = match_org(catalog, record.location, record.effective_department)
    if membership.site_id != site_id:
        membership.site_id = site_id
        changed = True
    if membership.department_id != department_id:
        membership.department_id = department_id
        changed = True
    if membership.org_source != "hr":
        membership.org_source = "hr"
        changed = True
    return changed


async def hr_record_for(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> DirectoryEmployee | None:
    """The current HR record that owns this account, if any."""
    return (
        await session.scalars(
            select(DirectoryEmployee)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.user_id == user_id,
                DirectoryEmployee.status == "active",
            )
            .order_by(DirectoryEmployee.employee_id)
            .limit(1)
        )
    ).first()


async def apply_hr_profiles(session: AsyncSession, tenant_id: uuid.UUID) -> dict[str, object]:
    """Full pass: make missing Sites/Departments, then refresh every HR-linked profile.

    Idempotent; run after every sync and by the scheduled jobs so existing data catches up.
    """
    changes = await ensure_org_from_directory(session, tenant_id)
    catalog = await load_org_catalog(session, tenant_id)
    rows = (
        await session.execute(
            select(DirectoryEmployee, Membership, User)
            .join(Membership, Membership.user_id == DirectoryEmployee.user_id)
            .join(User, User.id == Membership.user_id)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                Membership.tenant_id == tenant_id,
                DirectoryEmployee.status == "active",
            )
            .order_by(DirectoryEmployee.employee_id)
        )
    ).all()
    seen: set[uuid.UUID] = set()
    profiles = 0
    for record, membership, user in rows:
        # A record owns its account only when the membership carries its employee ID.
        if membership.id in seen or membership.employee_number not in (None, record.employee_id):
            continue
        seen.add(membership.id)
        profiles += int(apply_record_to_member(catalog, record, membership, user))
    await session.flush()
    records_filled = await fill_missing_org_on_records(session, tenant_id)
    # Department heads who left or moved are flagged for an admin.
    from app.domains.configuration.department_heads import check_department_heads

    heads_flagged = await check_department_heads(session, tenant_id)
    return {
        **changes.as_dict(),
        "profiles_updated": profiles,
        "records_filled": records_filled,
        "department_heads_flagged": heads_flagged,
    }


async def fill_missing_org_on_records(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID | None = None
) -> int:
    """Give ideas (and their charters) with no site or department the submitter's HR ones.

    Only blanks are filled: a site or department already on an idea or charter is never
    changed, so a person moving site later doesn't move their old ideas. A department is
    only filled where it fits the idea's site.
    """
    hr_members = select(Membership.user_id, Membership.site_id, Membership.department_id).where(
        Membership.tenant_id == tenant_id, Membership.org_source == "hr"
    )
    if user_id is not None:
        hr_members = hr_members.where(Membership.user_id == user_id)
    member = hr_members.subquery()
    filled = 0
    departments = await session.execute(
        update(Idea)
        .where(
            Idea.tenant_id == tenant_id,
            Idea.submitter_user_id == member.c.user_id,
            Idea.department_id.is_(None),
            member.c.department_id.is_not(None),
            or_(Idea.site_id.is_(None), Idea.site_id == member.c.site_id),
        )
        .values(department_id=member.c.department_id)
        .execution_options(synchronize_session=False)
    )
    sites = await session.execute(
        update(Idea)
        .where(
            Idea.tenant_id == tenant_id,
            Idea.submitter_user_id == member.c.user_id,
            Idea.site_id.is_(None),
            member.c.site_id.is_not(None),
        )
        .values(site_id=member.c.site_id)
        .execution_options(synchronize_session=False)
    )
    filled += (departments.rowcount or 0) + (sites.rowcount or 0)
    # Charters (and so projects) take a missing site/department from their idea.
    ideas = select(Idea.id, Idea.site_id, Idea.department_id).where(Idea.tenant_id == tenant_id)
    if user_id is not None:
        ideas = ideas.where(Idea.submitter_user_id == user_id)
    source = ideas.subquery()
    for column, value in (
        (ProjectCharter.site_id, source.c.site_id),
        (ProjectCharter.department_id, source.c.department_id),
    ):
        result = await session.execute(
            update(ProjectCharter)
            .where(
                and_(
                    ProjectCharter.tenant_id == tenant_id,
                    ProjectCharter.idea_id == source.c.id,
                    column.is_(None),
                    value.is_not(None),
                )
            )
            .values({column.key: value})
            .execution_options(synchronize_session=False)
        )
        filled += result.rowcount or 0
    return filled


async def refresh_member_from_hr(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> None:
    """Bring one member's profile in line with HR before it is shown or used as a default."""
    record = await hr_record_for(session, tenant_id, user_id)
    if record is None:
        return
    row = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)
        )
    ).one_or_none()
    if row is None or row[0].employee_number not in (None, record.employee_id):
        return
    await ensure_org_from_directory(session, tenant_id)
    catalog = await load_org_catalog(session, tenant_id)
    if apply_record_to_member(catalog, record, row[0], row[1]):
        await session.flush()
    await fill_missing_org_on_records(session, tenant_id, user_id)


async def refresh_hr_profiles(tenant_id: uuid.UUID, session: AsyncSession) -> dict[str, object]:
    """``apply_hr_profiles`` in its own transaction (scheduled jobs)."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        return await apply_hr_profiles(session, tenant_id)


__all__ = [
    "OrgChanges",
    "apply_hr_profiles",
    "apply_record_to_member",
    "ensure_org_from_directory",
    "fill_missing_org_on_records",
    "has_own_name",
    "hr_record_for",
    "refresh_hr_profiles",
    "refresh_member_from_hr",
]
