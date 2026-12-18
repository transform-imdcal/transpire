"""What approvers and Workspace Admins can do to an idea in approval, besides deciding.

- Add an approver: the assigned approver brings someone else into their step. Both must
  approve before the step completes (the added person's task is an "all" task).
- Reverse a decision: a Workspace Admin undoes an approval, rejection or correction request
  while the idea is in approval, rejected or returned, or approved with its charter not yet
  submitted, with a mandatory reason. The step goes back to the same approver. Reversing a
  final approval takes the not-yet-started project out of the portfolio; the draft charter is
  kept for when the idea is approved again.
- Edit as a reviewer: every approver on the idea's route, and the submitter's head of
  department, can correct the idea while it is in approval. Each edit is audited with the
  fields it changed.
"""

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.models import WorkflowVersion
from app.domains.configuration.repositories import SQLAlchemyConfigurationRepository
from app.domains.ideas.approval_notifications import dispatch_approval_notifications
from app.domains.ideas.approval_routing import (
    REVERSIBLE_DECISIONS,
    Approver,
    _copy_task,
    can_review_edit,
    is_submitters_hod,
    reverse_decision,
    transaction_time,
)
from app.domains.ideas.controllers import (
    IdeaAccessError,
    IdeaNotFoundError,
    IdeaValidationError,
    _validate_catalog,
    _validate_required_submission,
    get_idea_detail,
)
from app.domains.ideas.delegation import _excluded_users, _pending_task
from app.domains.ideas.models import Idea, IdeaApprovalStage, IdeaStatus
from app.domains.ideas.schemas import IdeaDetailRecord, IdeaUpsertCommand
from app.domains.identity.access import is_workspace_admin
from app.domains.identity.models import User
from app.domains.projects.models import Project, ProjectStatus

configuration = SQLAlchemyConfigurationRepository()

# Ideas whose decisions a Workspace Admin may still reverse.
REVERSIBLE_IDEA_STATUSES = (
    IdeaStatus.SUBMITTED,
    IdeaStatus.REJECTED,
    IdeaStatus.NEEDS_CORRECTION,
    # Approved, but the charter is not submitted yet, so delivery has not started.
    IdeaStatus.APPROVED,
    IdeaStatus.CHARTER_IN_PROGRESS,
)
APPROVED_IDEA_STATUSES = (IdeaStatus.APPROVED, IdeaStatus.CHARTER_IN_PROGRESS)
# Fields a reviewer edit may change; the rest of the record is the submitter's.
REVIEW_EDIT_FIELDS = (
    "idea_type",
    "project_category",
    "project_subtype",
    "site_id",
    "department_id",
    "category_id",
    "subcategory_id",
    "title",
    "problem_statement",
    "business_case",
    "measure_name",
    "current_state",
    "baseline_uom",
    "target_state",
    "target_uom",
    "target_completion_date",
    "impacts",
    "estimated_annual_saving",
    "cost_avoidance",
    "investment_required",
    "financial_currency",
    "impact_comment",
    "financial_comment",
)


class _ReasonedCommand(BaseModel):
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def reason_is_meaningful(cls, value: str) -> str:
        if len(value.strip()) < 10:
            raise ValueError("Give a reason of at least 10 characters.")
        return value.strip()


class AddApproverCommand(_ReasonedCommand):
    membership_id: uuid.UUID


class ReverseDecisionCommand(_ReasonedCommand):
    pass


# --------------------------------------------------------------------------- add approver


async def add_approver(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: AddApproverCommand,
    settings: Settings,
    session: AsyncSession,
) -> IdeaDetailRecord:
    """The assigned approver adds someone to their step; both must approve."""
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
        now = await transaction_time(session)
        who = task.assignee_name or "The approver"
        added = _copy_task(
            task,
            origin="added",
            completion="all",
            note=f"Added by {who}: {command.reason}",
            now=now,
            assignee=Approver(
                target.membership.id, target.user.id, target.user.display_name, target.user.email
            ),
        )
        session.add(added)
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type="idea.approver_added",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"{who} added {target.user.display_name} as an approver at {task.stage_name} "
                f"on {idea.reference}."
            ),
            details={
                "approval_round": task.round_number,
                "stage_order": task.stage_order,
                "stage_name": task.stage_name,
                "added_membership_id": str(target.membership.id),
                "reason": command.reason,
            },
        )
        await session.flush()
        await dispatch_approval_notifications(session, idea, settings)
    return await get_idea_detail(tenant_id, user_id, [], idea_id, session)


# ------------------------------------------------------------------------ admin reversal


async def reverse_approval_decision(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: ReverseDecisionCommand,
    settings: Settings,
    session: AsyncSession,
) -> IdeaDetailRecord:
    if not is_workspace_admin(roles):
        raise IdeaAccessError
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.status not in REVERSIBLE_IDEA_STATUSES:
            raise IdeaValidationError(
                "Decisions can be reversed only until the project charter is submitted. "
                "This idea's project has already started."
            )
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
        if task.status not in REVERSIBLE_DECISIONS:
            raise IdeaValidationError("Only an approval, rejection or correction can be reversed.")
        latest_round = await session.scalar(
            select(IdeaApprovalStage.round_number)
            .where(IdeaApprovalStage.tenant_id == tenant_id, IdeaApprovalStage.idea_id == idea_id)
            .order_by(IdeaApprovalStage.round_number.desc())
            .limit(1)
        )
        if task.round_number != latest_round:
            raise IdeaValidationError(
                "This decision belongs to an earlier approval round; the idea has been "
                "resubmitted since."
            )
        if idea.status == IdeaStatus.NEEDS_CORRECTION and task.status != "needs_correction":
            raise IdeaValidationError(
                "The idea is with the submitter for correction: reverse the correction request."
            )
        admin = await session.get(User, user_id)
        admin_name = admin.display_name if admin else "A Workspace Admin"
        previous_status = idea.status
        previous_decision = task.status
        version = (
            await session.get(WorkflowVersion, idea.workflow_version_id)
            if idea.workflow_version_id
            else None
        )
        project_removed = None
        if idea.status in APPROVED_IDEA_STATUSES:
            project = await session.scalar(
                select(Project)
                .where(Project.tenant_id == tenant_id, Project.idea_id == idea_id)
                .with_for_update()
            )
            if project is not None:
                if project.status != ProjectStatus.CHARTER_IN_PROGRESS.value:
                    raise IdeaValidationError(
                        "The project has already started, so the approval can no longer be "
                        "reversed."
                    )
                # Opened automatically at approval and nothing is planned on it yet (milestones
                # come with the submitted charter). It is opened again on re-approval.
                project_removed = project.reference
                await session.delete(project)
        now = await transaction_time(session)
        await reverse_decision(session, idea, version, task, admin_name, command.reason, now)
        idea.status = IdeaStatus.SUBMITTED
        label = {
            "approve": "approval",
            "reject": "rejection",
            "needs_correction": "correction request",
        }[previous_decision]
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type="idea.approval_reversed",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"{admin_name} reversed {task.assignee_name or 'the approver'}'s {label} at "
                f"{task.stage_name} on {idea.reference}."
            ),
            details={
                "approval_round": task.round_number,
                "stage_order": task.stage_order,
                "stage_name": task.stage_name,
                "reversed_decision": previous_decision,
                "decision_comment": task.decision_comment,
                "idea_status_before": previous_status.value,
                "project_removed": project_removed,
                "reason": command.reason,
            },
        )
        await session.flush()
        await dispatch_approval_notifications(session, idea, settings)
    return await get_idea_detail(tenant_id, user_id, roles, idea_id, session)


# ------------------------------------------------------------------------- reviewer edits


async def idea_stages(session: AsyncSession, idea: Idea) -> list[IdeaApprovalStage]:
    return list(
        (
            await session.scalars(
                select(IdeaApprovalStage).where(
                    IdeaApprovalStage.tenant_id == idea.tenant_id,
                    IdeaApprovalStage.idea_id == idea.id,
                )
            )
        ).all()
    )


def _comparable(value: object) -> object:
    if isinstance(value, (uuid.UUID, date, Decimal)):
        return str(value)
    if isinstance(value, list):
        return sorted(str(item) for item in value)
    return value


async def review_edit_idea(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    session: AsyncSession,
) -> IdeaDetailRecord:
    """An approver (or the submitter's HoD) corrects the idea while it is in approval.

    The route chosen at submission stays as it is, even if the edit would match other
    conditions: the approvers already working on it keep their tasks.
    """
    _validate_required_submission(command)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.status != IdeaStatus.SUBMITTED:
            raise IdeaValidationError("Approvers can edit an idea only while it is in approval.")
        if not can_review_edit(
            idea,
            await idea_stages(session, idea),
            user_id,
            await is_submitters_hod(session, idea, user_id),
        ):
            raise IdeaAccessError
        await _validate_catalog(session, tenant_id, command)
        values = command.model_dump()
        changed: dict[str, dict[str, object]] = {}
        for field in REVIEW_EDIT_FIELDS:
            before, after = getattr(idea, field), values[field]
            if _comparable(before) != _comparable(after):
                changed[field] = {"before": _comparable(before), "after": _comparable(after)}
                setattr(idea, field, after)
        if changed:
            editor = await session.get(User, user_id)
            record_audit_event(
                session,
                tenant_id=tenant_id,
                actor_user_id=user_id,
                subject_user_id=idea.submitter_user_id,
                event_type="idea.edited_by_reviewer",
                entity_type="idea",
                entity_id=idea.id,
                entity_reference=idea.reference,
                summary=(
                    f"{editor.display_name if editor else 'An approver'} edited "
                    f"{idea.reference} during approval ({len(changed)} field(s))."
                ),
                details={"changed": changed},
            )
        await session.flush()
    return await get_idea_detail(tenant_id, user_id, [], idea_id, session)
