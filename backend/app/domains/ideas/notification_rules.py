"""Notification rules an administrator sets up in the Notifications centre.

Two kinds, both run by the scheduled job (every 15 minutes):

* **Event** rules email people when something happens: an idea is submitted, approved or
  rejected, a charter is submitted, a milestone changes, benefits are submitted. They read
  the audit log from a cursor, so nothing is sent twice and nothing is missed.
* **Digest** rules send a daily or weekly list of ideas and projects.

Either kind is addressed dynamically: to the HoD or reporting manager (from the HR file) of
the people involved, so each one hears only about their own people; or to a user group,
named people, or the Workspace Admins, who hear about everything in scope. Filters reuse
the approval builder's conditions (idea type, pillar, site, department, category).
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.core.urls import preferences_link, tenant_frontend_url
from app.domains.audit.models import AuditEvent
from app.domains.communications.controllers import enqueue_email
from app.domains.communications.policy import (
    EVENT_LABELS,
    STATE_KEY,
    NotificationPolicy,
    NotificationRule,
    load_policy,
)
from app.domains.communications.schemas import EmailMessage
from app.domains.configuration.models import ApproverGroup
from app.domains.directory.models import DirectoryEmployee
from app.domains.ideas.models import Idea, IdeaStatus
from app.domains.ideas.route_flow import condition_matches, idea_facts
from app.domains.identity.access import ADMIN_ROLE_KEYS
from app.domains.identity.models import Membership, MembershipStatus, Role, User, membership_roles
from app.domains.projects.models import Project, ProjectTeamMember
from app.domains.tenants.models import Tenant

WORKSPACE_TIME = ZoneInfo("Asia/Kolkata")
MAX_EVENTS_PER_RUN = 500
MAX_ROWS_PER_DIGEST = 150

ACTIVE_PROJECT = {
    "charter_in_progress",
    "ready_to_start",
    "in_progress",
    "on_hold",
    "completion_review",
    "oe_verified",
    "finance_validation",
}
DONE_PROJECT = {"success", "unsuccessful"}
PROJECT_STATUS_LABELS = {
    "charter_in_progress": "Charter in progress",
    "ready_to_start": "Ready to start",
    "in_progress": "In progress",
    "on_hold": "On hold",
    "completion_review": "Completion review",
    "oe_verified": "OE verified",
    "finance_validation": "Finance validation",
    "success": "Successful",
    "unsuccessful": "Unsuccessful",
}
INCLUDE_LABELS = {
    "ideas_in_review": "Ideas in approval",
    "ideas_approved": "Approved ideas",
    "projects_active": "Projects under way",
    "projects_done": "Completed projects",
}


@dataclass
class RulesSummary:
    updates: int = 0
    digests: int = 0
    rules_run: list[str] = field(default_factory=list)


@dataclass
class Recipient:
    user_id: uuid.UUID
    name: str
    email: str


class _People:
    """Who people are, who their HoD and manager are, and how to email them."""

    def __init__(self, employees: list[DirectoryEmployee], users: list[User]) -> None:
        self.by_employee = {row.employee_id: row for row in employees}
        self.by_user = {row.user_id: row for row in employees if row.user_id}
        self.by_email = {row.email.casefold(): row for row in employees if row.email}
        self.users = {user.id: user for user in users}

    def record(self, user_id: uuid.UUID) -> DirectoryEmployee | None:
        user = self.users.get(user_id)
        return self.by_user.get(user_id) or (
            self.by_email.get(user.email.casefold()) if user else None
        )

    def head(self, user_id: uuid.UUID, relation: str) -> Recipient | None:
        record = self.record(user_id)
        if record is None:
            return None
        boss_id = record.hod_employee_id if relation == "hod" else record.manager_employee_id
        boss = self.by_employee.get(boss_id or "")
        if boss is None or not boss.user_id or boss.user_id == user_id:
            return None
        return self.recipient(boss.user_id)

    def recipient(self, user_id: uuid.UUID) -> Recipient | None:
        user = self.users.get(user_id)
        return Recipient(user.id, user.display_name, user.email) if user else None

    def name(self, user_id: uuid.UUID) -> str:
        user = self.users.get(user_id)
        return user.display_name if user else "A colleague"


async def _load_people(session: AsyncSession, tenant_id: uuid.UUID) -> _People:
    employees = (
        await session.scalars(
            select(DirectoryEmployee).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.status != "left"
            )
        )
    ).all()
    users = (
        await session.scalars(
            select(User)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.status.in_((MembershipStatus.ACTIVE, MembershipStatus.INVITED)),
            )
        )
    ).all()
    return _People(list(employees), list(users))


async def _fixed_audience(
    session: AsyncSession, tenant_id: uuid.UUID, rule: NotificationRule, people: _People
) -> list[Recipient]:
    """Recipients that don't depend on the idea: a group, named people, or the admins."""
    membership_ids: list[uuid.UUID] = []
    if rule.audience == "group" and rule.group_id:
        group = await session.get(ApproverGroup, rule.group_id)
        if group is not None and group.is_active and group.tenant_id == tenant_id:
            membership_ids = [uuid.UUID(str(value)) for value in group.member_membership_ids]
    elif rule.audience == "people":
        membership_ids = list(rule.membership_ids)
    if membership_ids:
        user_ids = (
            await session.scalars(
                select(Membership.user_id).where(
                    Membership.tenant_id == tenant_id, Membership.id.in_(membership_ids)
                )
            )
        ).all()
        return [found for user_id in user_ids if (found := people.recipient(user_id))]
    if rule.audience == "admins":
        user_ids = (
            await session.scalars(
                select(Membership.user_id)
                .join(membership_roles, membership_roles.c.membership_id == Membership.id)
                .join(Role, Role.id == membership_roles.c.role_id)
                .where(
                    Membership.tenant_id == tenant_id,
                    Membership.status == MembershipStatus.ACTIVE,
                    Role.tenant_id == tenant_id,
                    Role.key.in_(ADMIN_ROLE_KEYS),
                )
                .distinct()
            )
        ).all()
        return [found for user_id in user_ids if (found := people.recipient(user_id))]
    return []


def _in_scope(rule: NotificationRule, idea: Idea) -> bool:
    return condition_matches(
        {"match": rule.match, "rules": [item.model_dump() for item in rule.filters]},
        idea_facts(idea),
    )


async def _involved(session: AsyncSession, idea: Idea, project: Project | None) -> list[uuid.UUID]:
    """The people an item is about: the submitter, and the project team if there is one."""
    involved = [idea.submitter_user_id]
    if project is not None:
        team = (
            await session.scalars(
                select(ProjectTeamMember.user_id).where(
                    ProjectTeamMember.tenant_id == idea.tenant_id,
                    ProjectTeamMember.project_id == project.id,
                    ProjectTeamMember.status != "declined",
                )
            )
        ).all()
        involved += [user_id for user_id in team if user_id not in involved]
    return involved


def _send(
    session: AsyncSession,
    settings: Settings,
    tenant: Tenant,
    recipient: Recipient,
    template_key: str,
    subject: str,
    data: dict[str, object],
) -> None:
    enqueue_email(
        session,
        EmailMessage(
            tenant_id=tenant.id,
            recipient=recipient.email,
            template_key=template_key,
            subject=subject[:250],
            template_data={
                **data,
                "recipient_name": recipient.name,
                "tenant_name": tenant.name,
                **preferences_link(settings, tenant.slug),
            },
        ),
        settings,
    )


# --------------------------------------------------------------------------- event rules


def _trigger(event: AuditEvent) -> str | None:
    kind = event.event_type
    if kind in ("idea.submitted", "idea.resubmitted"):
        return "idea_submitted"
    if kind == "idea.approval_approve" and (event.details or {}).get("idea_status") == "approved":
        return "idea_approved"
    if kind == "idea.approval_reject":
        return "idea_rejected"
    if kind == "charter.submitted":
        return "charter_submitted"
    if kind in ("milestone.added", "milestone.updated", "milestone.replanned"):
        return "milestone_updated"
    if kind == "benefits.submitted":
        return "benefits_submitted"
    return None


async def _subject_of(
    session: AsyncSession, event: AuditEvent
) -> tuple[Idea, Project | None] | None:
    """The idea (and project) an audit event is about, found through its reference."""
    reference = event.entity_reference
    if not reference:
        return None
    idea = await session.scalar(
        select(Idea).where(Idea.tenant_id == event.tenant_id, Idea.reference == reference)
    )
    project = None
    if idea is None:
        project = await session.scalar(
            select(Project).where(
                Project.tenant_id == event.tenant_id, Project.reference == reference
            )
        )
        idea = await session.get(Idea, project.idea_id) if project else None
    elif event.entity_type.startswith(("project", "charter")) or event.event_type.startswith(
        ("milestone", "benefits")
    ):
        project = await session.scalar(
            select(Project).where(Project.tenant_id == event.tenant_id, Project.idea_id == idea.id)
        )
    return (idea, project) if idea else None


async def _run_events(
    session: AsyncSession,
    settings: Settings,
    tenant: Tenant,
    rules: list[NotificationRule],
    people: _People,
    since: datetime,
    until: datetime,
) -> tuple[int, datetime]:
    events = (
        await session.scalars(
            select(AuditEvent)
            .where(
                AuditEvent.tenant_id == tenant.id,
                AuditEvent.created_at > since,
                AuditEvent.created_at <= until,
                AuditEvent.event_type.in_(
                    (
                        "idea.submitted",
                        "idea.resubmitted",
                        "idea.approval_approve",
                        "idea.approval_reject",
                        "charter.submitted",
                        "milestone.added",
                        "milestone.updated",
                        "milestone.replanned",
                        "benefits.submitted",
                    )
                ),
            )
            .order_by(AuditEvent.created_at)
            .limit(MAX_EVENTS_PER_RUN)
        )
    ).all()
    sent = 0
    cursor = since
    fixed: dict[str, list[Recipient]] = {}
    for event in events:
        cursor = event.created_at
        trigger = _trigger(event)
        wanted = [rule for rule in rules if trigger in rule.events]
        if not wanted:
            continue
        found = await _subject_of(session, event)
        if found is None:
            continue
        idea, project = found
        for rule in wanted:
            if not _in_scope(rule, idea):
                continue
            involved = await _involved(session, idea, project)
            if rule.audience in ("hod", "reporting_manager"):
                recipients: dict[uuid.UUID, tuple[Recipient, list[str]]] = {}
                for user_id in involved:
                    head = people.head(user_id, rule.audience)
                    if head is not None and head.user_id != event.actor_user_id:
                        recipients.setdefault(head.user_id, (head, []))[1].append(
                            people.name(user_id)
                        )
                targets = list(recipients.values())
            else:
                if rule.id not in fixed:
                    fixed[rule.id] = await _fixed_audience(session, tenant.id, rule, people)
                targets = [
                    (person, [people.name(user_id) for user_id in involved])
                    for person in fixed[rule.id]
                    if person.user_id != event.actor_user_id
                ]
            label = EVENT_LABELS[trigger or ""]
            for recipient, about in targets:
                _send(
                    session,
                    settings,
                    tenant,
                    recipient,
                    "notification_update",
                    f"{idea.reference}: {label.removeprefix('An ').removeprefix('A ').lower()}",
                    {
                        "rule_name": rule.name,
                        "event_label": label,
                        "event_summary": event.summary,
                        "idea_reference": idea.reference,
                        "idea_title": idea.title,
                        "people": ", ".join(dict.fromkeys(about)),
                        "relation": {
                            "hod": "head of department",
                            "reporting_manager": "reporting manager",
                        }.get(rule.audience, ""),
                        "action_url": tenant_frontend_url(
                            settings,
                            tenant.slug,
                            f"/projects/{project.id}"
                            if project and trigger in ("milestone_updated", "benefits_submitted")
                            else f"/ideas/{idea.id}",
                        ),
                        "action_label": "Open it in TRANSPIRE",
                    },
                )
                sent += 1
    if len(events) < MAX_EVENTS_PER_RUN:
        cursor = until
    return sent, cursor


# --------------------------------------------------------------------------- digests


def digest_due(rule: NotificationRule, last_sent: datetime | None, now: datetime) -> bool:
    """Due once per day (or week) at or after the chosen hour, workspace time."""
    local = now.astimezone(WORKSPACE_TIME)
    if local.hour < rule.hour:
        return False
    if rule.frequency == "weekly" and local.weekday() != rule.weekday:
        return False
    if last_sent is None:
        return True
    return last_sent.astimezone(WORKSPACE_TIME).date() < local.date()


async def digest_rows(
    session: AsyncSession, settings: Settings, tenant: Tenant, rule: NotificationRule
) -> list[tuple[str, Idea, Project | None]]:
    """(section, idea, project) for everything the digest lists, before addressing."""
    rows: list[tuple[str, Idea, Project | None]] = []
    statuses: list[IdeaStatus] = []
    if "ideas_in_review" in rule.include:
        statuses.append(IdeaStatus.SUBMITTED)
    if "ideas_approved" in rule.include:
        statuses += [
            IdeaStatus.APPROVED,
            IdeaStatus.CHARTER_IN_PROGRESS,
            IdeaStatus.CHARTER_SUBMITTED,
        ]
    if statuses:
        ideas = (
            await session.scalars(
                select(Idea)
                .where(Idea.tenant_id == tenant.id, Idea.status.in_(statuses))
                .order_by(Idea.submitted_at.desc().nullslast())
                .limit(2000)
            )
        ).all()
        for idea in ideas:
            if _in_scope(rule, idea):
                section = (
                    "ideas_in_review" if idea.status == IdeaStatus.SUBMITTED else "ideas_approved"
                )
                rows.append((section, idea, None))
    project_statuses = (ACTIVE_PROJECT if "projects_active" in rule.include else set()) | (
        DONE_PROJECT if "projects_done" in rule.include else set()
    )
    if project_statuses:
        pairs = (
            await session.execute(
                select(Project, Idea)
                .join(Idea, Idea.id == Project.idea_id)
                .where(Project.tenant_id == tenant.id, Project.status.in_(project_statuses))
                .order_by(Project.updated_at.desc())
                .limit(2000)
            )
        ).all()
        for project, idea in pairs:
            if _in_scope(rule, idea):
                rows.append(
                    (
                        "projects_active" if project.status in ACTIVE_PROJECT else "projects_done",
                        idea,
                        project,
                    )
                )
    return rows


async def build_digests(
    session: AsyncSession,
    settings: Settings,
    tenant: Tenant,
    rule: NotificationRule,
    people: _People,
) -> list[tuple[Recipient, list[dict[str, object]]]]:
    """Each recipient with their digest sections; recipients with nothing to read are left out."""
    rows = await digest_rows(session, settings, tenant, rule)
    per: dict[uuid.UUID, tuple[Recipient, dict[str, list[dict[str, str]]]]] = {}
    fixed = (
        await _fixed_audience(session, tenant.id, rule, people)
        if rule.audience not in ("hod", "reporting_manager")
        else []
    )
    for section, idea, project in rows:
        involved = await _involved(session, idea, project)
        row = {
            "reference": project.reference if project else idea.reference,
            "title": idea.title,
            "people": ", ".join(people.name(user_id) for user_id in involved[:4])
            + (f" +{len(involved) - 4}" if len(involved) > 4 else ""),
            "status": PROJECT_STATUS_LABELS.get(project.status, project.status)
            if project
            else ("In approval" if idea.status == IdeaStatus.SUBMITTED else "Approved"),
            "url": tenant_frontend_url(
                settings, tenant.slug, f"/projects/{project.id}" if project else f"/ideas/{idea.id}"
            ),
        }
        if rule.audience in ("hod", "reporting_manager"):
            targets = {
                head.user_id: head
                for user_id in involved
                if (head := people.head(user_id, rule.audience))
            }
            audience = list(targets.values())
        else:
            audience = fixed
        for recipient in audience:
            sections = per.setdefault(recipient.user_id, (recipient, defaultdict(list)))[1]
            if sum(len(items) for items in sections.values()) < MAX_ROWS_PER_DIGEST:
                sections[section].append(row)
    return [
        (
            recipient,
            [
                {"title": INCLUDE_LABELS[key], "rows": sections[key]}
                for key in INCLUDE_LABELS
                if sections.get(key)
            ],
        )
        for recipient, sections in per.values()
    ]


def _digest_data(
    rule: NotificationRule, sections: list[dict[str, object]], now: datetime
) -> dict[str, object]:
    total = sum(len(section["rows"]) for section in sections)  # type: ignore[arg-type]
    return {
        "rule_name": rule.name,
        "period": "today" if rule.frequency == "daily" else "this week",
        "date_label": now.astimezone(WORKSPACE_TIME).strftime("%d %b %Y"),
        "total": str(total),
        "sections": sections,
        "relation": {"hod": "head of department", "reporting_manager": "reporting manager"}.get(
            rule.audience, ""
        ),
    }


# --------------------------------------------------------------------------- the job


async def run_notification_rules(
    tenant_id: uuid.UUID,
    settings: Settings,
    session: AsyncSession,
    now: datetime | None = None,
) -> RulesSummary:
    now = now or datetime.now(UTC)
    summary = RulesSummary()
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        tenant = await session.get(Tenant, tenant_id, with_for_update=True)
        if tenant is None:
            return summary
        policy: NotificationPolicy = load_policy(tenant)
        state = dict((tenant.settings or {}).get(STATE_KEY) or {})
        rules = [rule for rule in policy.rules if rule.enabled]
        event_rules = [rule for rule in rules if rule.trigger == "event"]
        digests = [rule for rule in rules if rule.trigger == "digest"]
        cursor_text = state.get("event_cursor")
        cursor = datetime.fromisoformat(str(cursor_text)) if cursor_text else None
        people = await _load_people(session, tenant_id) if rules else None

        if event_rules and cursor is not None and people is not None:
            # Never reach back more than a day, e.g. after the job was stopped for a while.
            since = max(cursor, now - timedelta(days=1))
            sent, cursor = await _run_events(
                session, settings, tenant, event_rules, people, since, now
            )
            summary.updates += sent
            summary.rules_run += [rule.name for rule in event_rules]
        else:
            cursor = now
        state["event_cursor"] = cursor.isoformat()

        sent_at = dict(state.get("digests") or {})
        for rule in digests:
            last = sent_at.get(rule.id)
            if not digest_due(rule, datetime.fromisoformat(str(last)) if last else None, now):
                continue
            assert people is not None
            for recipient, sections in await build_digests(session, settings, tenant, rule, people):
                data = _digest_data(rule, sections, now)
                _send(
                    session,
                    settings,
                    tenant,
                    recipient,
                    "notification_digest",
                    f"{rule.name}: {data['total']} item{'s' if data['total'] != '1' else ''} {data['period']}",
                    {
                        **data,
                        "action_url": tenant_frontend_url(settings, tenant.slug, "/home"),
                        "action_label": "Open TRANSPIRE",
                    },
                )
                summary.digests += 1
            sent_at[rule.id] = now.isoformat()
            summary.rules_run.append(rule.name)
        state["digests"] = {
            key: value
            for key, value in sent_at.items()
            if key in {rule.id for rule in policy.rules}
        }
        tenant.settings = {**(tenant.settings or {}), STATE_KEY: state}
    return summary


async def preview_rule_audience(
    tenant_id: uuid.UUID, rule: NotificationRule, settings: Settings, session: AsyncSession
) -> list[dict[str, object]]:
    """Who a digest would go to right now and how many items each would read."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        tenant = await session.get(Tenant, tenant_id)
        assert tenant is not None
        people = await _load_people(session, tenant_id)
        if rule.trigger == "event":
            if rule.audience in ("hod", "reporting_manager"):
                heads = {
                    head.user_id: head
                    for record in people.by_user.values()
                    if record.user_id and (head := people.head(record.user_id, rule.audience))
                }
                return [
                    {"name": head.name, "email": head.email, "items": None}
                    for head in sorted(heads.values(), key=lambda item: item.name)[:200]
                ]
            return [
                {"name": person.name, "email": person.email, "items": None}
                for person in await _fixed_audience(session, tenant_id, rule, people)
            ]
        digests = await build_digests(session, settings, tenant, rule, people)
        return sorted(
            (
                {
                    "name": recipient.name,
                    "email": recipient.email,
                    "items": sum(len(section["rows"]) for section in sections),
                }  # type: ignore[arg-type]
                for recipient, sections in digests
            ),
            key=lambda item: str(item["name"]),
        )[:200]
