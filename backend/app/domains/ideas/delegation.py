"""Delegating an approval: the assigned approver hands their task to someone else.

Used when an approver feels the decision needs someone more senior (or better placed). A
reason is mandatory and is kept on both tasks: the delegator's task closes as ``delegated``
with the reason as its comment, and the delegate gets a fresh pending task in the same step,
with the same completion rule and position, a new deadline and an approval request email.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.repositories import SQLAlchemyConfigurationRepository
from app.domains.ideas.approval_notifications import dispatch_approval_notifications
from app.domains.ideas.approval_routing import OPEN_STATUSES
from app.domains.ideas.controllers import (
    IdeaAccessError,
    IdeaNotFoundError,
    IdeaValidationError,
    get_idea_detail,
)
from app.domains.ideas.models import Idea, IdeaApprovalStage, IdeaStatus
from app.domains.ideas.schemas import (
    DelegateApprovalCommand,
    DelegateCandidate,
    IdeaDetailRecord,
)

# The delegate's task carries "Delegated by <name>: <reason>" so the route and the request
# email can explain why it arrived.
DELEGATED_BY = "Delegated by "
configuration = SQLAlchemyConfigurationRepository()


async def _pending_task(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
) -> IdeaApprovalStage:
    task = await session.scalar(
        select(IdeaApprovalStage)
        .where(
            IdeaApprovalStage.tenant_id == tenant_id,
            IdeaApprovalStage.id == stage_id,
            IdeaApprovalStage.idea_id == idea_id,
        )
        .with_for_update()
    )
    if task is None:
        raise IdeaNotFoundError
    if task.assignee_user_id != user_id:
        raise IdeaAccessError
    if task.status != "pending":
        raise IdeaValidationError("This approval item is no longer pending.")
    return task


async def _excluded_users(
    session: AsyncSession, idea: Idea, task: IdeaApprovalStage
) -> set[uuid.UUID]:
    """Who cannot receive this task: the submitter, anyone already open on the step, and
    anyone who has already delegated this step in this round (no passing it back)."""
    rows = (
        await session.execute(
            select(IdeaApprovalStage.assignee_user_id, IdeaApprovalStage.status).where(
                IdeaApprovalStage.tenant_id == idea.tenant_id,
                IdeaApprovalStage.idea_id == idea.id,
                IdeaApprovalStage.round_number == task.round_number,
                IdeaApprovalStage.stage_order == task.stage_order,
            )
        )
    ).all()
    taken = {
        user_id
        for user_id, status in rows
        if user_id and (status in OPEN_STATUSES or status == "delegated")
    }
    return taken | {idea.submitter_user_id}


async def search_delegates(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    query: str,
    session: AsyncSession,
) -> list[DelegateCandidate]:
    """People the assigned approver can hand this task to, matching a name or email."""
    term = query.strip()
    if len(term) < 2:
        return []
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        task = await _pending_task(session, tenant_id, user_id, idea_id, stage_id)
        idea = await session.get(Idea, task.idea_id)
        if idea is None:
            raise IdeaNotFoundError
        excluded = await _excluded_users(session, idea, task)
        records = await configuration.list_workflow_assignees(
            session, tenant_id, search=term, limit=30
        )
        return [
            DelegateCandidate(
                membership_id=record.membership.id,
                display_name=record.user.display_name,
                email=record.user.email,
                status=record.status,
            )
            for record in records
            if record.user.id not in excluded
        ][:10]


async def delegate_approval(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: DelegateApprovalCommand,
    settings: Settings,
    session: AsyncSession,
) -> IdeaDetailRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        task = await _pending_task(session, tenant_id, user_id, idea_id, stage_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.status != IdeaStatus.SUBMITTED:
            raise IdeaValidationError("This idea is no longer awaiting approval.")
        target = next(
            (
                record
                for record in await configuration.list_workflow_assignees(session, tenant_id)
                if record.membership.id == command.membership_id
            ),
            None,
        )
        if target is None:
            raise IdeaValidationError(
                "Choose an active member or invited person of this workspace."
            )
        if target.user.id == user_id:
            raise IdeaValidationError("Choose someone other than yourself.")
        if target.user.id == idea.submitter_user_id:
            raise IdeaValidationError("The submitter cannot approve their own idea.")
        if target.user.id in await _excluded_users(session, idea, task):
            raise IdeaValidationError(
                f"{target.user.display_name} is already on this step or has delegated it."
            )

        now = datetime.now(UTC)
        reason = command.reason.strip()
        delegator = task.assignee_name or "The approver"
        task.status = "delegated"
        task.decision_comment = reason
        task.actioned_at = now
        task.resolution_note = f"Delegated to {target.user.display_name}."
        session.add(
            IdeaApprovalStage(
                tenant_id=tenant_id,
                idea_id=idea.id,
                round_number=task.round_number,
                stage_order=task.stage_order,
                stage_key=task.stage_key,
                stage_name=task.stage_name,
                sla_hours=task.sla_hours,
                completion=task.completion,
                sequence=task.sequence,
                assignee_membership_id=target.membership.id,
                assignee_user_id=target.user.id,
                assignee_name=target.user.display_name,
                assignee_email=target.user.email,
                status="pending",
                due_at=now + timedelta(hours=task.sla_hours),
                resolution_note=f"{DELEGATED_BY}{delegator}: {reason}",
            )
        )
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type="idea.approval_delegated",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"{delegator} delegated {task.stage_name} on {idea.reference} "
                f"to {target.user.display_name}."
            ),
            details={
                "approval_round": task.round_number,
                "stage_order": task.stage_order,
                "stage_name": task.stage_name,
                "delegate_membership_id": str(target.membership.id),
                "reason": reason,
            },
        )
        await session.flush()
        await dispatch_approval_notifications(session, idea, settings)
    return await get_idea_detail(tenant_id, user_id, [], idea_id, session)
