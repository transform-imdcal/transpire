"""The Notifications centre: what Workspace Admins and members can change about email."""

import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.communications.models import EmailDelivery
from app.domains.communications.policy import (
    BY_KEY,
    CATALOG,
    EVENT_LABELS,
    PLACEHOLDERS,
    NotificationPolicy,
    NotificationRule,
    TypeSetting,
    load_policy,
    opted_out,
    store_policy,
)
from app.domains.communications.previews import render_preview
from app.domains.configuration.models import ApproverGroup
from app.domains.identity.models import Membership, User
from app.domains.tenants.models import Tenant

SAMPLE_SUBJECTS = {
    "approval_request": "Approval needed: IDEA-FY2627-AHD-0042",
    "approval_withdrawn": "No longer needed: IDEA-FY2627-AHD-0042",
    "approval_overdue": "Overdue by 2 days: approval for IDEA-FY2627-AHD-0042",
    "approval_escalation": "Stuck approval: IDEA-FY2627-AHD-0042 is waiting on Priya Sharma",
    "comment_request": "Your view is requested on IDEA-FY2627-AHD-0042",
    "idea_submission_confirmation": "We received your idea IDEA-FY2627-AHD-0042",
    "idea_needs_correction": "Changes requested on IDEA-FY2627-AHD-0042",
    "idea_rejected": "Decision on IDEA-FY2627-AHD-0042",
    "idea_reclassified": "IDEA-FY2627-AHD-0042 was reclassified",
    "comment_posted": "New comment on IDEA-FY2627-AHD-0042",
    "endorsement_request": "Jordan Lee asked for your support",
    "project_charter_ready": "Approved: write the charter for IDEA-FY2627-AHD-0042",
    "project_team_invitation": "You're invited to PRJ-2026-0007",
    "check_in_reminder": "Ideas are waiting for you",
    "notification_update": "IDEA-FY2627-AHD-0042: idea is submitted",
    "notification_digest": "HoD weekly summary: 3 items this week",
}


class NotificationsAdminError(ValueError):
    """A policy that can't be saved; the message is safe to show."""


class TypeView(BaseModel):
    key: str
    group: str
    label: str
    description: str
    audience: str
    locked: bool
    default_opt_out_allowed: bool
    setting: TypeSetting
    sent_30d: int = 0
    suppressed_30d: int = 0


class NamedOption(BaseModel):
    id: uuid.UUID
    name: str


class NotificationsCentre(BaseModel):
    types: list[TypeView]
    policy: NotificationPolicy
    placeholders: dict[str, str]
    events: dict[str, str]
    groups: list[NamedOption]
    people: list[dict[str, str]] = Field(default_factory=list)


class PreviewCommand(BaseModel):
    template_key: str = Field(min_length=2, max_length=100)
    subject: str = Field(default="", max_length=200)
    intro: str = Field(default="", max_length=1000)


class PreviewResult(BaseModel):
    subject: str
    html_body: str
    text_body: str


async def _centre(session: AsyncSession, tenant_id: uuid.UUID) -> NotificationsCentre:
    tenant = await session.get(Tenant, tenant_id)
    policy = load_policy(tenant)
    since = datetime.now(UTC) - timedelta(days=30)
    counts = (
        await session.execute(
            select(EmailDelivery.template_key, EmailDelivery.status, func.count())
            .where(EmailDelivery.tenant_id == tenant_id, EmailDelivery.created_at >= since)
            .group_by(EmailDelivery.template_key, EmailDelivery.status)
        )
    ).all()
    sent: dict[str, int] = {}
    suppressed: dict[str, int] = {}
    for key, status, count in counts:
        bucket = suppressed if str(getattr(status, "value", status)) == "suppressed" else sent
        bucket[key] = bucket.get(key, 0) + int(count)
    groups = (
        await session.execute(
            select(ApproverGroup.id, ApproverGroup.name)
            .where(ApproverGroup.tenant_id == tenant_id, ApproverGroup.is_active.is_(True))
            .order_by(ApproverGroup.name)
        )
    ).all()
    chosen = {str(value) for rule in policy.rules for value in rule.membership_ids}
    people = (
        (
            await session.execute(
                select(Membership.id, User.display_name, User.email)
                .join(User, User.id == Membership.user_id)
                .where(
                    Membership.tenant_id == tenant_id,
                    Membership.id.in_([uuid.UUID(value) for value in chosen]),
                )
            )
        ).all()
        if chosen
        else []
    )
    return NotificationsCentre(
        types=[
            TypeView(
                key=kind.key,
                group=kind.group,
                label=kind.label,
                description=kind.description,
                audience=kind.audience,
                locked=kind.locked,
                default_opt_out_allowed=kind.opt_out_allowed,
                setting=policy.setting(kind.key),
                sent_30d=sent.get(kind.key, 0),
                suppressed_30d=suppressed.get(kind.key, 0),
            )
            for kind in CATALOG
        ],
        policy=policy,
        placeholders=PLACEHOLDERS,
        events=EVENT_LABELS,
        groups=[NamedOption(id=row[0], name=row[1]) for row in groups],
        people=[
            {"membership_id": str(row[0]), "display_name": row[1], "email": row[2]}
            for row in people
        ],
    )


async def get_notifications_centre(
    tenant_id: uuid.UUID, session: AsyncSession
) -> NotificationsCentre:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        return await _centre(session, tenant_id)


async def update_notifications_centre(
    tenant_id: uuid.UUID, user_id: uuid.UUID, policy: NotificationPolicy, session: AsyncSession
) -> NotificationsCentre:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        group_ids = {rule.group_id for rule in policy.rules if rule.group_id}
        if group_ids:
            found = set(
                (
                    await session.scalars(
                        select(ApproverGroup.id).where(
                            ApproverGroup.tenant_id == tenant_id, ApproverGroup.id.in_(group_ids)
                        )
                    )
                ).all()
            )
            if group_ids - found:
                raise NotificationsAdminError("A rule names a user group that no longer exists.")
        member_ids = {value for rule in policy.rules for value in rule.membership_ids}
        if member_ids:
            found = set(
                (
                    await session.scalars(
                        select(Membership.id).where(
                            Membership.tenant_id == tenant_id, Membership.id.in_(member_ids)
                        )
                    )
                ).all()
            )
            if member_ids - found:
                raise NotificationsAdminError("A rule names someone who isn't in this workspace.")
        # Locked emails keep only their wording; switching them off isn't stored.
        policy.types = {
            key: (
                TypeSetting(subject=value.subject, intro=value.intro)
                if BY_KEY[key].locked
                else value
            )
            for key, value in policy.types.items()
        }
        tenant = await session.get(Tenant, tenant_id)
        assert tenant is not None
        before = load_policy(tenant)
        store_policy(tenant, policy)
        changed_types = sorted(key for key in BY_KEY if before.setting(key) != policy.setting(key))
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=None,
            event_type="configuration.notifications_updated",
            entity_type="tenant",
            entity_id=tenant_id,
            entity_reference=None,
            summary="Updated the notification settings.",
            details={
                "changed_emails": changed_types,
                "reminders": policy.reminders.model_dump(),
                "rules": [rule.name for rule in policy.rules],
            },
        )
        await session.flush()
        return await _centre(session, tenant_id)


async def preview_notification(
    tenant_id: uuid.UUID, command: PreviewCommand, settings: Settings, session: AsyncSession
) -> PreviewResult:
    if command.template_key not in BY_KEY:
        raise NotificationsAdminError("Unknown email type.")
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        tenant = await session.get(Tenant, tenant_id)
    rendered = render_preview(
        command.template_key,
        SAMPLE_SUBJECTS.get(command.template_key, BY_KEY[command.template_key].label),
        tenant_name=tenant.name if tenant else "Your workspace",
        public_app_url=settings.public_app_url,
        custom_subject=command.subject,
        custom_intro=command.intro,
    )
    return PreviewResult(**rendered)


# --------------------------------------------------------------------------- members' choices


class PersonalEmailChoice(BaseModel):
    key: str
    group: str
    label: str
    description: str
    can_turn_off: bool
    receiving: bool


async def personal_email_choices(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> list[PersonalEmailChoice]:
    """Every email the workspace sends that this person might get, and whether they can opt out."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        policy = load_policy(await session.get(Tenant, tenant_id))
        user = await session.get(User, user_id)
        profile = user.profile_settings if user else {}
    choices = []
    for kind in CATALOG:
        setting = policy.setting(kind.key)
        if kind.locked or not setting.enabled or kind.group == "rules":
            continue
        choices.append(
            PersonalEmailChoice(
                key=kind.key,
                group=kind.group,
                label=kind.label,
                description=kind.description,
                can_turn_off=setting.opt_out_allowed,
                receiving=not (setting.opt_out_allowed and opted_out(profile, kind.key)),
            )
        )
    return choices


async def preview_rule(
    tenant_id: uuid.UUID, rule: NotificationRule, settings: Settings, session: AsyncSession
) -> list[dict[str, object]]:
    from app.domains.ideas.notification_rules import preview_rule_audience

    return await preview_rule_audience(tenant_id, rule, settings, session)
