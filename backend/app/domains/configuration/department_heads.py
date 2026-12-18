"""Department heads: who heads each department, kept by admins as layered rules.

The HR file's HoD column holds *functional* heads (AI, Network, Infra under IT), not the head
of the department, and its reporting lines cannot say where a region's responsibility stops
(Head of IT India reports to a global CTO who is also in IT). So the head is not derived:
admins keep one rule per department and place, and TRANSPIRE helps.

- A rule's place is a site, a country (every site with that country) or the whole group.
  A "Department head" approval step uses the most specific rule that covers the submitter:
  their site, then their site's country, then the group.
- Suggestions rank the people of a department and place by how many of them report to each,
  directly or indirectly, in the HR file. They are never applied on their own.
- After every HR sync the rules are checked: a head who left, moved department or moved out
  of the rule's place is flagged for an admin (who can confirm an intended exception).
"""

import csv
import io
import uuid
from dataclasses import dataclass

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.models import (
    ConfigurationItem,
    DepartmentHeadRule,
    DepartmentSite,
)
from app.domains.configuration.org import load_org_catalog, match_org
from app.domains.directory.models import DirectoryEmployee
from app.domains.identity.models import Membership, MembershipStatus, User

SCOPES = ("site", "country", "group")
SCOPE_LABELS = {"site": "Site", "country": "Country", "group": "Group"}
# Why a rule needs an admin's eye. "vacant": no head (the person's membership was removed).
ATTENTION_LABELS = {
    "vacant": "No head",
    "inactive": "Head can no longer approve",
    "left": "Head has left",
    "moved_department": "Head moved department",
    "moved_place": "Head moved location",
}


class DepartmentHeadError(Exception):
    """A rule that cannot be saved; the message is safe to show."""


# ------------------------------------------------------------------------------- schemas


class DepartmentHeadRuleCommand(BaseModel):
    department_id: uuid.UUID
    scope: str = Field(pattern=r"^(site|country|group)$")
    site_id: uuid.UUID | None = None
    country: str | None = Field(default=None, max_length=80)
    membership_id: uuid.UUID

    @field_validator("country")
    @classmethod
    def tidy_country(cls, value: str | None) -> str | None:
        return " ".join(value.split()) or None if value else None


class DepartmentHeadRuleRecord(BaseModel):
    id: uuid.UUID
    department_id: uuid.UUID
    scope: str
    site_id: uuid.UUID | None
    country: str | None
    place: str
    membership_id: uuid.UUID | None
    head_name: str | None
    head_email: str | None
    employee_id: str | None
    attention: str
    attention_label: str
    attention_note: str


class DepartmentRecord(BaseModel):
    id: uuid.UUID
    name: str
    site_ids: list[uuid.UUID]
    applies_to_all_sites: bool


class SiteRecord(BaseModel):
    id: uuid.UUID
    name: str
    country: str | None


class DepartmentHeadsOverview(BaseModel):
    departments: list[DepartmentRecord]
    sites: list[SiteRecord]
    countries: list[str]
    rules: list[DepartmentHeadRuleRecord]
    # Sites with no country: their people only get site or group rules.
    sites_without_country: int


class HeadSuggestion(BaseModel):
    employee_id: str
    display_name: str
    email: str | None
    location: str
    # People of this department and place who report to them, directly or indirectly.
    reports: int
    membership_id: uuid.UUID | None
    can_approve: bool


class ImportResult(BaseModel):
    saved: int
    errors: list[str]


# ------------------------------------------------------------------------------- helpers


def scope_key(scope: str, site_id: uuid.UUID | None, country: str | None) -> str:
    if scope == "site":
        return f"site:{site_id}"
    if scope == "country":
        return f"country:{(country or '').casefold()}"
    return "group"


def _place(rule: DepartmentHeadRule, site_names: dict[uuid.UUID, str]) -> str:
    if rule.scope == "site":
        return site_names.get(rule.site_id, "Unknown site") if rule.site_id else "Unknown site"
    if rule.scope == "country":
        return rule.country or ""
    return "Whole group"


async def _sites(session: AsyncSession, tenant_id: uuid.UUID) -> list[ConfigurationItem]:
    return list(
        (
            await session.scalars(
                select(ConfigurationItem)
                .where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.kind == "site",
                    ConfigurationItem.is_active.is_(True),
                )
                .order_by(ConfigurationItem.sort_order, ConfigurationItem.name)
            )
        ).all()
    )


async def _department(
    session: AsyncSession, tenant_id: uuid.UUID, department_id: uuid.UUID
) -> ConfigurationItem:
    department = await session.get(ConfigurationItem, department_id)
    if department is None or department.tenant_id != tenant_id or department.kind != "department":
        raise DepartmentHeadError("Choose a department.")
    return department


async def _head_records(
    session: AsyncSession, tenant_id: uuid.UUID, membership_ids: set[uuid.UUID]
) -> dict[uuid.UUID, tuple[Membership, User, DirectoryEmployee | None]]:
    if not membership_ids:
        return {}
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.tenant_id == tenant_id, Membership.id.in_(membership_ids))
        )
    ).all()
    user_ids = [user.id for _, user in rows]
    records: dict[uuid.UUID, DirectoryEmployee] = {}
    for record in (
        await session.scalars(
            select(DirectoryEmployee)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.user_id.in_(user_ids),
            )
            # The active record wins over an old one for the same account.
            .order_by(DirectoryEmployee.status.desc())
        )
    ).all():
        if record.user_id and (
            record.user_id not in records or records[record.user_id].status != "active"
        ):
            records[record.user_id] = record
    return {membership.id: (membership, user, records.get(user.id)) for membership, user in rows}


# ------------------------------------------------------------------------------- overview


async def department_heads_overview(
    tenant_id: uuid.UUID, session: AsyncSession
) -> DepartmentHeadsOverview:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        return await _overview(session, tenant_id)


async def _overview(session: AsyncSession, tenant_id: uuid.UUID) -> DepartmentHeadsOverview:
    sites = await _sites(session, tenant_id)
    site_names = {site.id: site.name for site in sites}
    departments = list(
        (
            await session.scalars(
                select(ConfigurationItem)
                .where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.kind == "department",
                    ConfigurationItem.is_active.is_(True),
                )
                .order_by(ConfigurationItem.name)
            )
        ).all()
    )
    scopes: dict[uuid.UUID, list[uuid.UUID]] = {}
    for department_id, site_id in (
        await session.execute(
            select(DepartmentSite.department_id, DepartmentSite.site_id).where(
                DepartmentSite.tenant_id == tenant_id
            )
        )
    ).all():
        scopes.setdefault(department_id, []).append(site_id)
    rules = list(
        (
            await session.scalars(
                select(DepartmentHeadRule).where(DepartmentHeadRule.tenant_id == tenant_id)
            )
        ).all()
    )
    heads = await _head_records(
        session, tenant_id, {rule.membership_id for rule in rules if rule.membership_id}
    )
    order = {scope: index for index, scope in enumerate(("group", "country", "site"))}
    rules.sort(key=lambda rule: (order[rule.scope], _place(rule, site_names).casefold()))
    return DepartmentHeadsOverview(
        departments=[
            DepartmentRecord(
                id=department.id,
                name=department.name,
                site_ids=scopes.get(department.id, []),
                applies_to_all_sites=department.applies_to_all_sites,
            )
            for department in departments
        ],
        sites=[SiteRecord(id=site.id, name=site.name, country=site.country) for site in sites],
        countries=sorted({site.country for site in sites if site.country}, key=str.casefold),
        rules=[_rule_record(rule, heads, site_names) for rule in rules],
        sites_without_country=sum(1 for site in sites if not site.country),
    )


def _rule_record(
    rule: DepartmentHeadRule,
    heads: dict[uuid.UUID, tuple[Membership, User, DirectoryEmployee | None]],
    site_names: dict[uuid.UUID, str],
) -> DepartmentHeadRuleRecord:
    head = heads.get(rule.membership_id) if rule.membership_id else None
    attention = rule.attention or ("vacant" if rule.membership_id is None else "")
    return DepartmentHeadRuleRecord(
        id=rule.id,
        department_id=rule.department_id,
        scope=rule.scope,
        site_id=rule.site_id,
        country=rule.country,
        place=_place(rule, site_names),
        membership_id=rule.membership_id,
        head_name=head[1].display_name if head else None,
        head_email=head[1].email if head else None,
        employee_id=head[2].employee_id if head and head[2] else None,
        attention=attention,
        attention_label=ATTENTION_LABELS.get(attention, ""),
        attention_note=rule.attention_note if rule.attention else "",
    )


# --------------------------------------------------------------------------------- saving


async def save_department_head_rule(
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    command: DepartmentHeadRuleCommand,
    session: AsyncSession,
) -> DepartmentHeadsOverview:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await _save_rule(session, tenant_id, actor_user_id, command)
        return await _overview(session, tenant_id)


async def _save_rule(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    command: DepartmentHeadRuleCommand,
) -> DepartmentHeadRule:
    department = await _department(session, tenant_id, command.department_id)
    site_id = command.site_id if command.scope == "site" else None
    country = command.country if command.scope == "country" else None
    place = "the whole group"
    if command.scope == "site":
        site = await session.get(ConfigurationItem, site_id) if site_id else None
        if site is None or site.tenant_id != tenant_id or site.kind != "site":
            raise DepartmentHeadError("Choose the site this rule is for.")
        place = site.name
    elif command.scope == "country":
        if not country:
            raise DepartmentHeadError("Choose the country this rule is for.")
        known = {
            site.country.casefold(): site.country
            for site in await _sites(session, tenant_id)
            if site.country
        }
        if country.casefold() not in known:
            raise DepartmentHeadError(
                f"No site is in {country}. Set the country on its sites first."
            )
        country = known[country.casefold()]
        place = country
    member = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id, Membership.id == command.membership_id
        )
    )
    if member is None or member.status not in (MembershipStatus.ACTIVE, MembershipStatus.INVITED):
        raise DepartmentHeadError("Choose an active member as the head.")
    user = await session.get(User, member.user_id)
    key = scope_key(command.scope, site_id, country)
    rule = await session.scalar(
        select(DepartmentHeadRule).where(
            DepartmentHeadRule.tenant_id == tenant_id,
            DepartmentHeadRule.department_id == department.id,
            DepartmentHeadRule.scope_key == key,
        )
    )
    previous = rule.membership_id if rule else None
    if rule is None:
        rule = DepartmentHeadRule(
            tenant_id=tenant_id,
            department_id=department.id,
            scope=command.scope,
            site_id=site_id,
            country=country,
            scope_key=key,
        )
        session.add(rule)
    rule.membership_id = member.id
    rule.attention = ""
    rule.attention_note = ""
    rule.acknowledged = ""
    rule.updated_by_user_id = actor_user_id
    await session.flush()
    name = user.display_name if user else "a member"
    record_audit_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        subject_user_id=user.id if user else None,
        event_type="department_head.set",
        entity_type="department_head_rule",
        entity_id=rule.id,
        entity_reference=department.name,
        summary=f"Set {name} as head of {department.name} for {place}.",
        details={
            "department": department.name,
            "scope": command.scope,
            "place": place,
            "previous_membership_id": str(previous) if previous else None,
        },
    )
    return rule


async def delete_department_head_rule(
    tenant_id: uuid.UUID, actor_user_id: uuid.UUID, rule_id: uuid.UUID, session: AsyncSession
) -> DepartmentHeadsOverview:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        rule = await _rule(session, tenant_id, rule_id)
        department = await session.get(ConfigurationItem, rule.department_id)
        site_names = {site.id: site.name for site in await _sites(session, tenant_id)}
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            subject_user_id=None,
            event_type="department_head.removed",
            entity_type="department_head_rule",
            entity_id=rule.id,
            entity_reference=department.name if department else None,
            summary=(
                f"Removed the {department.name if department else 'department'} head rule "
                f"for {_place(rule, site_names)}."
            ),
        )
        await session.delete(rule)
        await session.flush()
        return await _overview(session, tenant_id)


async def acknowledge_department_head_rule(
    tenant_id: uuid.UUID, actor_user_id: uuid.UUID, rule_id: uuid.UUID, session: AsyncSession
) -> DepartmentHeadsOverview:
    """An admin confirms a flagged rule is right as it is (e.g. the head sits in Group IT)."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        rule = await _rule(session, tenant_id, rule_id)
        if rule.membership_id is None or rule.attention in ("", "left", "inactive"):
            raise DepartmentHeadError("Choose a new head: this one can no longer approve.")
        department = await session.get(ConfigurationItem, rule.department_id)
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            subject_user_id=None,
            event_type="department_head.confirmed",
            entity_type="department_head_rule",
            entity_id=rule.id,
            entity_reference=department.name if department else None,
            summary=(
                f"Kept the {department.name if department else 'department'} head despite: "
                f"{rule.attention_note or ATTENTION_LABELS.get(rule.attention, rule.attention)}"
            ),
        )
        rule.acknowledged = rule.attention
        rule.attention = ""
        rule.attention_note = ""
        rule.updated_by_user_id = actor_user_id
        await session.flush()
        return await _overview(session, tenant_id)


async def _rule(
    session: AsyncSession, tenant_id: uuid.UUID, rule_id: uuid.UUID
) -> DepartmentHeadRule:
    rule = await session.scalar(
        select(DepartmentHeadRule)
        .where(DepartmentHeadRule.tenant_id == tenant_id, DepartmentHeadRule.id == rule_id)
        .with_for_update()
    )
    if rule is None:
        raise DepartmentHeadError("That rule no longer exists.")
    return rule


# ---------------------------------------------------------------------------- suggestions


@dataclass
class _Placed:
    record: DirectoryEmployee
    site_id: uuid.UUID | None
    department_id: uuid.UUID | None


async def _placed_employees(session: AsyncSession, tenant_id: uuid.UUID) -> list[_Placed]:
    catalog = await load_org_catalog(session, tenant_id)
    records = (
        await session.scalars(
            select(DirectoryEmployee).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.status == "active"
            )
        )
    ).all()
    placed = []
    for record in records:
        site_id, department_id = match_org(catalog, record.location, record.effective_department)
        placed.append(_Placed(record, site_id, department_id))
    return placed


async def suggest_department_heads(
    tenant_id: uuid.UUID,
    department_id: uuid.UUID,
    scope: str,
    site_id: uuid.UUID | None,
    country: str | None,
    session: AsyncSession,
) -> list[HeadSuggestion]:
    """The people of a department and place with the most people reporting to them there."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await _department(session, tenant_id, department_id)
        sites = await _sites(session, tenant_id)
        if scope == "site":
            place_sites = {site_id} if site_id else set()
        elif scope == "country":
            wanted = (country or "").casefold()
            place_sites = {site.id for site in sites if (site.country or "").casefold() == wanted}
        else:
            place_sites = {site.id for site in sites}
        everyone = await _placed_employees(session, tenant_id)
        members = {
            item.record.employee_id: item
            for item in everyone
            if item.department_id == department_id and item.site_id in place_sites
        }
        manager_of = {item.record.employee_id: item.record.manager_employee_id for item in everyone}
        reports: dict[str, int] = dict.fromkeys(members, 0)
        for employee_id in members:
            seen = {employee_id}
            manager = manager_of.get(employee_id)
            # Climb while the chain stays inside this department and place.
            while manager and manager in members and manager not in seen:
                reports[manager] += 1
                seen.add(manager)
                manager = manager_of.get(manager)
        ranked = sorted(
            (employee_id for employee_id, count in reports.items() if count),
            key=lambda employee_id: (
                -reports[employee_id],
                members[employee_id].record.display_name,
            ),
        )[:5]
        user_ids = [members[e].record.user_id for e in ranked if members[e].record.user_id]
        memberships = (
            {
                membership.user_id: membership
                for membership in (
                    await session.scalars(
                        select(Membership).where(
                            Membership.tenant_id == tenant_id, Membership.user_id.in_(user_ids)
                        )
                    )
                ).all()
            }
            if user_ids
            else {}
        )
        suggestions = []
        for employee_id in ranked:
            record = members[employee_id].record
            membership = memberships.get(record.user_id) if record.user_id else None
            suggestions.append(
                HeadSuggestion(
                    employee_id=record.employee_id,
                    display_name=record.display_name,
                    email=record.email,
                    location=record.location,
                    reports=reports[employee_id],
                    membership_id=membership.id if membership else None,
                    can_approve=bool(
                        membership
                        and membership.status in (MembershipStatus.ACTIVE, MembershipStatus.INVITED)
                    ),
                )
            )
        return suggestions


# ---------------------------------------------------------------------------- resolution


@dataclass
class HeadLookup:
    membership_id: uuid.UUID | None
    note: str


async def find_department_head(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    department_id: uuid.UUID | None,
    site_id: uuid.UUID | None,
) -> HeadLookup:
    """The head for a department at a site: the site's rule, else its country's, else the
    group's. The note says which rule answered, for the route and the builder's test."""
    if department_id is None:
        return HeadLookup(None, "Department head: the submitter has no department.")
    department = await session.get(ConfigurationItem, department_id)
    name = department.name if department else "the department"
    rules = {
        rule.scope_key: rule
        for rule in (
            await session.scalars(
                select(DepartmentHeadRule).where(
                    DepartmentHeadRule.tenant_id == tenant_id,
                    DepartmentHeadRule.department_id == department_id,
                )
            )
        ).all()
    }
    site = await session.get(ConfigurationItem, site_id) if site_id else None
    candidates: list[tuple[str, str]] = []
    if site is not None:
        candidates.append((scope_key("site", site.id, None), site.name))
        if site.country:
            candidates.append((scope_key("country", None, site.country), site.country))
    candidates.append(("group", "whole group"))
    for key, label in candidates:
        rule = rules.get(key)
        if rule is None:
            continue
        if rule.membership_id is None:
            return HeadLookup(None, f"Department head: the {name} · {label} rule has no head.")
        return HeadLookup(rule.membership_id, f"Department head: {name} · {label} rule.")
    where = f" at {site.name}" if site else ""
    return HeadLookup(None, f"Department head: no rule for {name}{where}.")


# ------------------------------------------------------------------------------- checking


async def check_department_heads(session: AsyncSession, tenant_id: uuid.UUID) -> int:
    """After an HR sync: flag rules whose head left, moved department or moved out of the
    rule's place. Returns how many rules were newly flagged. Runs in the caller's
    transaction."""
    rules = list(
        (
            await session.scalars(
                select(DepartmentHeadRule).where(DepartmentHeadRule.tenant_id == tenant_id)
            )
        ).all()
    )
    if not rules:
        return 0
    heads = await _head_records(
        session, tenant_id, {rule.membership_id for rule in rules if rule.membership_id}
    )
    catalog = await load_org_catalog(session, tenant_id)
    sites = {site.id: site for site in await _sites(session, tenant_id)}
    flagged = 0
    for rule in rules:
        code, note = "", ""
        head = heads.get(rule.membership_id) if rule.membership_id else None
        if head is None:
            code, note = "vacant", "The head's membership was removed."
        else:
            membership, user, record = head
            if membership.status not in (MembershipStatus.ACTIVE, MembershipStatus.INVITED):
                code, note = (
                    "inactive",
                    f"{user.display_name}'s access is {membership.status.value}.",
                )
            elif record is not None and record.status == "left":
                code, note = "left", f"{user.display_name} has left, per the HR file."
            elif record is not None and record.status == "active":
                site_id, department_id = match_org(
                    catalog, record.location, record.effective_department
                )
                site = sites.get(site_id) if site_id else None
                if department_id != rule.department_id:
                    code = "moved_department"
                    note = (
                        f"{user.display_name} is now in "
                        f"{record.effective_department or 'no department'} in the HR file."
                    )
                elif rule.scope == "site" and site_id != rule.site_id:
                    code = "moved_place"
                    note = f"{user.display_name} is now at {record.location or 'no location'}."
                elif rule.scope == "country" and (
                    site is None
                    or (site.country or "").casefold() != (rule.country or "").casefold()
                ):
                    code = "moved_place"
                    note = (
                        f"{user.display_name} is now at {record.location or 'no location'}"
                        f"{f' ({site.country})' if site and site.country else ''}."
                    )
        if code and code == rule.acknowledged:
            # An admin confirmed this situation is intended.
            code, note = "", ""
        elif rule.acknowledged and code != rule.acknowledged:
            # The confirmed situation has changed; a new one is raised afresh.
            rule.acknowledged = ""
        if code != rule.attention:
            flagged += int(bool(code))
            rule.attention, rule.attention_note = code, note[:400]
    await session.flush()
    return flagged


# ---------------------------------------------------------------------------- spreadsheet

CSV_HEADERS = [
    "Department",
    "Level",
    "Site or country",
    "Head employee ID",
    "Head email",
    "Head name",
]


async def export_department_heads(tenant_id: uuid.UUID, session: AsyncSession) -> str:
    """Every department and place with its head, plus one blank line per department with
    no rule, ready to fill in and upload."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        overview = await _overview(session, tenant_id)
    names = {department.id: department.name for department in overview.departments}
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(CSV_HEADERS)
    covered = set()
    for rule in overview.rules:
        covered.add(rule.department_id)
        writer.writerow(
            [
                names.get(rule.department_id, ""),
                SCOPE_LABELS[rule.scope],
                rule.place if rule.scope != "group" else "",
                rule.employee_id or "",
                rule.head_email or "",
                rule.head_name or "",
            ]
        )
    for department in overview.departments:
        if department.id not in covered:
            writer.writerow([department.name, "Country", "", "", "", ""])
    return out.getvalue()


async def import_department_heads(
    tenant_id: uuid.UUID, actor_user_id: uuid.UUID, content: bytes, session: AsyncSession
) -> ImportResult:
    """Save every complete line; lines with no head are ignored, faulty lines are reported
    and nothing else on them changes."""
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DepartmentHeadError("Save the sheet as CSV (UTF-8) and upload it again.") from error
    rows = list(csv.reader(io.StringIO(text)))
    if not rows or [cell.strip().casefold() for cell in rows[0][:4]] != [
        header.casefold() for header in CSV_HEADERS[:4]
    ]:
        raise DepartmentHeadError(
            "Use the downloaded sheet: its first columns must be "
            + ", ".join(CSV_HEADERS[:4])
            + "."
        )
    saved, errors = 0, []
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        departments = {
            item.name.casefold(): item.id
            for item in (
                await session.scalars(
                    select(ConfigurationItem).where(
                        ConfigurationItem.tenant_id == tenant_id,
                        ConfigurationItem.kind == "department",
                        ConfigurationItem.is_active.is_(True),
                    )
                )
            ).all()
        }
        sites = {site.name.casefold(): site.id for site in await _sites(session, tenant_id)}
        for number, row in enumerate(rows[1:], start=2):
            cells = [cell.strip() for cell in row] + [""] * 6
            department, level, where, employee_id, email = cells[:5]
            if not any(cells[:5]):
                continue
            if not employee_id and not email:
                continue
            label = f"Line {number}"
            department_id = departments.get(department.casefold())
            if department_id is None:
                errors.append(f"{label}: no department called “{department}”.")
                continue
            scope = level.casefold()
            if scope not in SCOPES:
                errors.append(f"{label}: Level must be Site, Country or Group.")
                continue
            site_id = sites.get(where.casefold()) if scope == "site" else None
            if scope == "site" and site_id is None:
                errors.append(f"{label}: no site called “{where}”.")
                continue
            membership_id = await _membership_for_head(session, tenant_id, employee_id, email)
            if membership_id is None:
                errors.append(
                    f"{label}: {employee_id or email} has no TRANSPIRE account in this workspace."
                )
                continue
            try:
                async with session.begin_nested():
                    await _save_rule(
                        session,
                        tenant_id,
                        actor_user_id,
                        DepartmentHeadRuleCommand(
                            department_id=department_id,
                            scope=scope,
                            site_id=site_id,
                            country=where if scope == "country" else None,
                            membership_id=membership_id,
                        ),
                    )
                saved += 1
            except DepartmentHeadError as error:
                errors.append(f"{label}: {error}")
    return ImportResult(saved=saved, errors=errors[:50])


async def _membership_for_head(
    session: AsyncSession, tenant_id: uuid.UUID, employee_id: str, email: str
) -> uuid.UUID | None:
    user_id = None
    if employee_id:
        user_id = await session.scalar(
            select(DirectoryEmployee.user_id).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.employee_id == employee_id.upper(),
                DirectoryEmployee.user_id.is_not(None),
            )
        )
    if user_id is None and email:
        user_id = await session.scalar(select(User.id).where(User.email == email.casefold()))
    if user_id is None:
        return None
    return await session.scalar(
        select(Membership.id).where(
            Membership.tenant_id == tenant_id, Membership.user_id == user_id
        )
    )
