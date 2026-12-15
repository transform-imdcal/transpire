"""Workspace Admins correct how an idea is classified, at any stage after submission.

Only classification changes: idea type, project category, CAPEX sub-category, site, department,
category and subcategory (which carries the SQDCP pillar). The idea's content, figures and team
stay the owner's. Every change needs a reason, is audited, and the owner is told by email.
The approval route chosen at submission is not recalculated.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.core.urls import preferences_link, tenant_frontend_url
from app.domains.audit.controllers import record_audit_event
from app.domains.communications.controllers import enqueue_email
from app.domains.communications.schemas import EmailMessage
from app.domains.configuration.models import ConfigurationItem
from app.domains.ideas.approval_notifications import IDEA_PREFERENCE, wants_email
from app.domains.ideas.models import Idea, IdeaStatus, ProjectCharter
from app.domains.ideas.schemas import IdeaReclassifyCommand, IdeaUpsertCommand
from app.domains.identity.access import is_workspace_admin
from app.domains.identity.models import User
from app.domains.identity.schemas import SessionIdentity
from app.domains.tenants.models import Tenant

PROJECT_CATEGORIES = ("Lean Six Sigma", "Improvement Project", "Capex Project")
CATALOG_FIELDS = ("site_id", "department_id", "category_id", "subcategory_id")
TEXT_FIELDS = ("idea_type", "project_category", "project_subtype")
LABELS = {
    "idea_type": "Idea type",
    "project_category": "Project category",
    "project_subtype": "CAPEX sub-category",
    "site_id": "Site",
    "department_id": "Department",
    "category_id": "Category",
    "subcategory_id": "Subcategory",
}


class ReclassifyAccessError(Exception):
    pass


class ReclassifyError(ValueError):
    """A change that can't be made; the message is safe to show."""


def can_reclassify(idea: Idea, roles: list[str]) -> bool:
    return is_workspace_admin(roles) and idea.status != IdeaStatus.DRAFT


async def _names(session: AsyncSession, tenant_id: uuid.UUID, ids: set[uuid.UUID]) -> dict:
    if not ids:
        return {}
    rows = await session.execute(
        select(ConfigurationItem.id, ConfigurationItem.name).where(
            ConfigurationItem.tenant_id == tenant_id, ConfigurationItem.id.in_(ids)
        )
    )
    return dict(rows.all())


def _shown(field: str, value: object, names: dict) -> str:
    if value is None or value == "":
        return "Not set"
    if field in CATALOG_FIELDS:
        return str(names.get(value, "Unknown"))
    if field == "idea_type":
        return "Project" if value == "project" else "Kaizen"
    return str(value)


async def reclassify_idea(
    *,
    tenant_id: uuid.UUID,
    actor: SessionIdentity,
    roles: list[str],
    idea_id: uuid.UUID,
    command: IdeaReclassifyCommand,
    settings: Settings,
    session: AsyncSession,
) -> list[dict[str, str]]:
    from app.domains.ideas.controllers import IdeaNotFoundError, _validate_catalog

    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if not can_reclassify(idea, roles):
            raise ReclassifyAccessError

        wanted = command.model_dump(exclude={"reason"})
        if wanted["idea_type"] == "kaizen":
            wanted["project_category"] = None
            wanted["project_subtype"] = None
        else:
            if wanted["project_category"] not in PROJECT_CATEGORIES:
                raise ReclassifyError("Choose a project category.")
            if wanted["project_category"] != "Capex Project":
                wanted["project_subtype"] = None
            elif not wanted["project_subtype"]:
                raise ReclassifyError("Choose a CAPEX sub-category.")
        from app.domains.ideas.controllers import IdeaValidationError

        try:
            await _validate_catalog(
                session,
                tenant_id,
                IdeaUpsertCommand(**wanted, process_area_id=idea.process_area_id),
            )
        except IdeaValidationError as error:
            raise ReclassifyError(str(error)) from error

        before = {field: getattr(idea, field) for field in (*TEXT_FIELDS, *CATALOG_FIELDS)}
        changed = [field for field, value in wanted.items() if before[field] != value]
        if not changed:
            raise ReclassifyError("Nothing changed. Pick a different value to reclassify.")
        names = await _names(
            session,
            tenant_id,
            {
                value
                for field in CATALOG_FIELDS
                for value in (before[field], wanted[field])
                if isinstance(value, uuid.UUID)
            },
        )
        changes = [
            {
                "field": LABELS[field],
                "from": _shown(field, before[field], names),
                "to": _shown(field, wanted[field], names),
            }
            for field in changed
        ]
        for field in changed:
            setattr(idea, field, wanted[field])

        # A charter that simply followed the idea's site/department follows it again.
        charter = await session.scalar(
            select(ProjectCharter).where(
                ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id
            )
        )
        if charter is not None:
            for field in ("site_id", "department_id"):
                if field in changed and getattr(charter, field) in (None, before[field]):
                    setattr(charter, field, wanted[field])

        reason = command.reason.strip()
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            subject_user_id=idea.submitter_user_id,
            event_type="idea.reclassified",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"Reclassified {idea.reference}: "
                + "; ".join(f"{c['field']} {c['from']} → {c['to']}" for c in changes)
                + f". Reason: {reason}"
            ),
            details={"changes": changes, "reason": reason},
        )

        owner = await session.get(User, idea.submitter_user_id)
        if owner and owner.id != actor.user.id and wants_email(owner, IDEA_PREFERENCE):
            tenant = await session.get(Tenant, tenant_id)
            slug = tenant.slug if tenant else ""
            enqueue_email(
                session,
                EmailMessage(
                    tenant_id=tenant_id,
                    recipient=owner.email,
                    template_key="idea_reclassified",
                    subject=f"{idea.reference} was reclassified",
                    template_data={
                        "recipient_name": owner.display_name,
                        "tenant_name": tenant.name if tenant else "your organisation",
                        "admin_name": actor.user.display_name,
                        "idea_reference": idea.reference,
                        "idea_title": idea.title,
                        "changes": [[c["field"], f"{c['from']} → {c['to']}"] for c in changes],
                        "reason": reason,
                        "action_url": tenant_frontend_url(settings, slug, f"/ideas/{idea.id}"),
                        "action_label": "View your idea",
                        **preferences_link(settings, slug),
                    },
                ),
                settings,
            )
        return changes


__all__ = [
    "ReclassifyAccessError",
    "ReclassifyError",
    "can_reclassify",
    "reclassify_idea",
]
