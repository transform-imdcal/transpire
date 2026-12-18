import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.core.urls import preferences_link, tenant_frontend_url
from app.domains.audit.controllers import record_audit_event
from app.domains.communications.controllers import enqueue_email
from app.domains.communications.schemas import EmailMessage
from app.domains.configuration.capex import CAPEX_PROJECT_CATEGORY
from app.domains.configuration.models import (
    ApproverGroup,
    ConfigurationItem,
    DepartmentSite,
    WorkflowDefinition,
    WorkflowVersion,
    WorkflowVersionStatus,
)
from app.domains.ideas.approval_notifications import (
    IDEA_PREFERENCE,
    dispatch_approval_notifications,
    notify_submitter_of_decision,
    wants_email,
)
from app.domains.ideas.approval_routing import (
    activate_next_step,
    approver_label,
    can_review_edit,
    close_round,
    collapse_steps,
    complete_task,
    instantiate_round,
    is_submitters_hod,
    return_to_previous_level,
    stage_levels,
    transaction_time,
)
from app.domains.ideas.charter_defaults import default_oe_lead
from app.domains.ideas.comments import unanswered_for
from app.domains.ideas.fx import ExchangeRateUnavailableError, get_inr_usd_rate
from app.domains.ideas.models import (
    Idea,
    IdeaApprovalStage,
    IdeaBankPolicy,
    IdeaJoinRequest,
    IdeaStatus,
    JoinRequestStatus,
    ProjectCharter,
)
from app.domains.ideas.org_fallback import effective_site_id
from app.domains.ideas.reclassify import can_reclassify
from app.domains.ideas.reference import (
    next_reference,
    reference_site_code,
    site_short_code,
    submitter_site_id,
)
from app.domains.ideas.repositories import SQLAlchemyIdeaRepository
from app.domains.ideas.route_flow import route_stages
from app.domains.ideas.schemas import (
    ApprovalContractPreview,
    ApprovalDecisionCommand,
    ApprovalStagePreview,
    ApprovalStageRecord,
    ApprovalWorkItem,
    CatalogItem,
    CharterIdeaContext,
    CharterMilestone,
    CharterWorkspaceRecord,
    EditableIdeaRecord,
    HomeIdeaSummary,
    HomeWorkspaceSummary,
    IdeaBankEntry,
    IdeaBankPolicyCommand,
    IdeaBankPolicySummary,
    IdeaDetailRecord,
    IdeaJourneyStage,
    IdeaRecord,
    IdeaSubmissionCatalog,
    IdeaSummaryRecord,
    IdeaUpsertCommand,
    JoinRequestCommand,
    JoinRequestRecord,
    JoinState,
    ProjectCharterCommand,
    ProjectCharterRecord,
    ReclassifyState,
    TeamPerson,
)
from app.domains.identity.access import can_contribute, is_workspace_admin
from app.domains.identity.models import Membership, MembershipStatus, User
from app.domains.projects.access import visible_idea_ids
from app.domains.projects.controllers import (
    assign_project_team,
    create_baseline_milestones,
    create_project_from_submitted_charter,
    open_project_for_approved_idea,
)
from app.domains.projects.models import Project, ProjectTeamMember
from app.domains.tenants.models import Tenant


class IdeaNotFoundError(Exception):
    pass


class CommentsNeedReviewError(Exception):
    def __init__(self, count: int) -> None:
        super().__init__(count)
        self.count = count


class IdeaValidationError(Exception):
    pass


class IdeaAccessError(Exception):
    pass


repository = SQLAlchemyIdeaRepository()


def _record(idea: Idea) -> IdeaRecord:
    return IdeaRecord(
        id=idea.id,
        reference=idea.reference,
        status=idea.status.value,
        idea_type=idea.idea_type,
        title=idea.title,
        category_id=idea.category_id,
        subcategory_id=idea.subcategory_id,
        process_area_id=idea.process_area_id,
        impacts=idea.impacts,
        updated_at=idea.updated_at,
        submitted_at=idea.submitted_at,
        draft_step=idea.draft_step,
    )


def _editable_record(idea: Idea, correction_reason: str | None = None) -> EditableIdeaRecord:
    return EditableIdeaRecord(
        id=idea.id,
        reference=idea.reference,
        status=idea.status.value,
        updated_at=idea.updated_at,
        correction_reason=correction_reason,
        draft_step=idea.draft_step,
        idea_type=idea.idea_type,
        project_category=idea.project_category,
        project_subtype=idea.project_subtype,
        site_id=idea.site_id,
        department_id=idea.department_id,
        category_id=idea.category_id,
        subcategory_id=idea.subcategory_id,
        process_area_id=idea.process_area_id,
        title=idea.title,
        problem_statement=idea.problem_statement,
        business_case=idea.business_case,
        measure_name=idea.measure_name,
        current_state=idea.current_state,
        baseline_uom=idea.baseline_uom,
        target_state=idea.target_state,
        target_uom=idea.target_uom,
        target_completion_date=idea.target_completion_date,
        impacts=idea.impacts,
        estimated_annual_saving=idea.estimated_annual_saving,
        cost_avoidance=idea.cost_avoidance,
        investment_required=idea.investment_required,
        financial_currency=idea.financial_currency,
        impact_comment=idea.impact_comment,
        financial_comment=idea.financial_comment,
    )


def _as_usd(value: Decimal | None, rate: Decimal | None, currency: str = "INR") -> Decimal | None:
    """USD equivalent. The stored rate is INR→USD, so other currencies show no conversion."""
    if value is None:
        return None
    if currency == "USD":
        return value
    if currency != "INR" or rate is None:
        return None
    return (value * rate).quantize(Decimal("0.01"))


def _charter_record(charter: ProjectCharter) -> ProjectCharterRecord:
    return ProjectCharterRecord(
        id=charter.id,
        sponsor=charter.sponsor,
        leader=charter.leader,
        sponsor_user_id=charter.sponsor_user_id,
        leader_user_id=charter.leader_user_id,
        department_id=charter.department_id,
        site_id=charter.site_id,
        start_date=charter.start_date,
        target_completion_date=charter.target_completion_date,
        team_members=charter.team_members,
        team_membership_ids=charter.team_membership_ids,
        in_scope=charter.in_scope,
        out_of_scope=charter.out_of_scope,
        objective=charter.objective,
        benefit_type=charter.benefit_type,
        kpi_name=charter.kpi_name,
        budget_approved=charter.budget_approved,
        impact_areas=charter.impact_areas,
        belt_level=charter.belt_level,
        action_items=charter.action_items,
        milestone_plan=charter.milestone_plan or [],
        monthly_tracking=charter.monthly_tracking,
        status="submitted" if charter.submitted_at else "draft",
        updated_at=charter.updated_at,
        submitted_at=charter.submitted_at,
    )


async def _instantiate_approval_stages(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    idea: Idea,
    version: WorkflowVersion,
    round_number: int = 1,
) -> None:
    if not await instantiate_round(session, idea, version, round_number, datetime.now(UTC)):
        raise IdeaValidationError(
            "No approver is available for this idea's approval route. "
            "Ask a Workspace Admin to check the approval workflow and approver groups."
        )


async def _validate_catalog(
    session: AsyncSession, tenant_id: uuid.UUID, command: IdeaUpsertCommand
) -> None:
    expected = {
        "site": command.site_id,
        "department": command.department_id,
        "category": command.category_id,
        "subcategory": command.subcategory_id,
        "process_area": command.process_area_id,
    }
    identifiers = [identifier for identifier in expected.values() if identifier]
    if not identifiers:
        await _validate_capex_subtype(session, tenant_id, command)
        return
    records = list(
        (
            await session.scalars(
                select(ConfigurationItem).where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.id.in_(identifiers),
                    ConfigurationItem.is_active.is_(True),
                )
            )
        ).all()
    )
    by_id = {record.id: record for record in records}
    for kind, identifier in expected.items():
        if identifier and (identifier not in by_id or by_id[identifier].kind != kind):
            raise IdeaValidationError(f"Select an active {kind.replace('_', ' ')}.")
    if command.department_id:
        department = by_id[command.department_id]
        if command.site_id is None:
            raise IdeaValidationError("Select a site for the department.")
        assigned = department.applies_to_all_sites or bool(
            await session.scalar(
                select(DepartmentSite.id).where(
                    DepartmentSite.tenant_id == tenant_id,
                    DepartmentSite.department_id == command.department_id,
                    DepartmentSite.site_id == command.site_id,
                )
            )
        )
        if not assigned and department.parent_id != command.site_id:
            raise IdeaValidationError("The selected department does not belong to that site.")
    if command.subcategory_id and by_id[command.subcategory_id].parent_id != command.category_id:
        raise IdeaValidationError("The selected subcategory does not belong to that category.")
    await _validate_capex_subtype(session, tenant_id, command)


async def _validate_capex_subtype(
    session: AsyncSession, tenant_id: uuid.UUID, command: IdeaUpsertCommand
) -> None:
    """CAPEX sub-categories come from the workspace's own register."""
    if command.idea_type != "project" or command.project_category != CAPEX_PROJECT_CATEGORY:
        return
    if not command.project_subtype:
        return
    exists = await session.scalar(
        select(ConfigurationItem.id).where(
            ConfigurationItem.tenant_id == tenant_id,
            ConfigurationItem.kind == "capex_subtype",
            ConfigurationItem.name == command.project_subtype,
            ConfigurationItem.is_active.is_(True),
        )
    )
    if exists is None:
        raise IdeaValidationError("Select an active CAPEX sub-category.")


async def _follow_site(session: AsyncSession, tenant_id: uuid.UUID, idea: Idea) -> None:
    """A draft nobody else has seen takes a new reference when its site changes."""
    current = reference_site_code(idea.reference)
    if current is None or idea.site_id is None:
        return
    if await site_short_code(session, tenant_id, idea.site_id) != current:
        idea.reference = await next_reference(session, tenant_id, idea.site_id)


def _apply(idea: Idea, command: IdeaUpsertCommand) -> None:
    for field, value in command.model_dump().items():
        setattr(idea, field, value)


def _validate_required_submission(command: IdeaUpsertCommand) -> None:
    missing = []
    for label, value in (
        ("category", command.category_id),
        ("subcategory", command.subcategory_id),
        ("title", command.title.strip()),
        ("problem statement", command.problem_statement.strip()),
        ("business case", command.business_case.strip()),
        ("what you are measuring", command.measure_name.strip()),
        ("current state", command.current_state.strip()),
        ("target state", command.target_state.strip()),
        ("impact", command.impacts),
    ):
        if not value:
            missing.append(label)
    if missing:
        raise IdeaValidationError(f"Complete the required fields: {', '.join(missing)}.")


async def save_idea(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    command: IdeaUpsertCommand,
    session: AsyncSession,
    idea_id: uuid.UUID | None = None,
) -> IdeaRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await _validate_catalog(session, tenant_id, command)
        created = idea_id is None
        if idea_id:
            idea = await repository.get_editable(session, tenant_id, idea_id, user_id)
            if idea is None:
                raise IdeaNotFoundError
        else:
            site_id = command.site_id or await submitter_site_id(session, tenant_id, user_id)
            idea = Idea(
                tenant_id=tenant_id,
                submitter_user_id=user_id,
                reference=await next_reference(session, tenant_id, site_id),
                status=IdeaStatus.DRAFT,
            )
            session.add(idea)
        _apply(idea, command)
        if not created and idea.status == IdeaStatus.DRAFT:
            await _follow_site(session, tenant_id, idea)
        await session.flush()
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=user_id,
            event_type=(
                "idea.draft_created"
                if created
                else "idea.correction_updated"
                if idea.status == IdeaStatus.NEEDS_CORRECTION
                else "idea.draft_updated"
            ),
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"Created draft {idea.reference}."
                if created
                else f"Updated {idea.reference} at submission step {idea.draft_step}."
            ),
            details={"status": idea.status.value, "draft_step": idea.draft_step},
        )
        await session.refresh(idea)
        return _record(idea)


async def submit_idea(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    session: AsyncSession,
    settings: Settings | None = None,
) -> IdeaRecord:
    return await _submit_editable_idea(
        tenant_id, user_id, idea_id, command, session, settings, expected=IdeaStatus.DRAFT
    )


async def resubmit_idea(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    session: AsyncSession,
    settings: Settings | None = None,
) -> IdeaRecord:
    return await _submit_editable_idea(
        tenant_id,
        user_id,
        idea_id,
        command,
        session,
        settings,
        expected=IdeaStatus.NEEDS_CORRECTION,
    )


async def _submit_editable_idea(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    session: AsyncSession,
    settings: Settings | None,
    *,
    expected: IdeaStatus,
) -> IdeaRecord:
    _validate_required_submission(command)
    fx_rate = None
    if settings is not None:
        try:
            fx_rate = await get_inr_usd_rate(settings)
        except ExchangeRateUnavailableError:
            pass
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await _validate_catalog(session, tenant_id, command)
        idea = await repository.get_editable(session, tenant_id, idea_id, user_id)
        if idea is None or idea.status != expected:
            raise IdeaNotFoundError
        if expected == IdeaStatus.NEEDS_CORRECTION:
            workflow_version = await session.scalar(
                select(WorkflowVersion).where(
                    WorkflowVersion.tenant_id == tenant_id,
                    WorkflowVersion.id == idea.workflow_version_id,
                )
            )
        else:
            workflow_version = await session.scalar(
                select(WorkflowVersion)
                .where(
                    WorkflowVersion.tenant_id == tenant_id,
                    WorkflowVersion.status == WorkflowVersionStatus.PUBLISHED,
                )
                .limit(1)
            )
        if workflow_version is None:
            if expected == IdeaStatus.NEEDS_CORRECTION:
                raise IdeaValidationError("The captured approval contract is no longer available.")
            raise IdeaValidationError("No published approval contract is available.")
        round_number = (
            int(
                await session.scalar(
                    select(func.coalesce(func.max(IdeaApprovalStage.round_number), 0)).where(
                        IdeaApprovalStage.tenant_id == tenant_id,
                        IdeaApprovalStage.idea_id == idea.id,
                    )
                )
                or 0
            )
            + 1
        )
        _apply(idea, command)
        idea.workflow_version_id = workflow_version.id
        idea.status = IdeaStatus.SUBMITTED
        if idea.submitted_at is None:
            idea.submitted_at = datetime.now(UTC)
        if fx_rate is not None:
            idea.usd_exchange_rate = fx_rate.rate
            idea.fx_rate_date = fx_rate.rate_date
        await session.flush()
        await _instantiate_approval_stages(
            session, tenant_id, idea, workflow_version, round_number=round_number
        )
        if settings is not None:
            await dispatch_approval_notifications(session, idea, settings)
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=user_id,
            event_type=(
                "idea.resubmitted" if expected == IdeaStatus.NEEDS_CORRECTION else "idea.submitted"
            ),
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"Resubmitted {idea.reference} for approval round {round_number}."
                if expected == IdeaStatus.NEEDS_CORRECTION
                else f"Submitted {idea.reference} for approval."
            ),
            details={
                "approval_round": round_number,
                "workflow_version_id": str(workflow_version.id),
            },
        )
        await session.refresh(idea)
        return _record(idea)


async def get_editable_idea(
    tenant_id: uuid.UUID, user_id: uuid.UUID, idea_id: uuid.UUID, session: AsyncSession
) -> EditableIdeaRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await repository.get_editable(session, tenant_id, idea_id, user_id)
        if idea is None:
            # Approvers and the submitter's HoD open the same form to correct an idea that
            # is in approval; they save with PUT /ideas/{id}/review-edit.
            idea = await session.scalar(
                select(Idea).where(
                    Idea.tenant_id == tenant_id,
                    Idea.id == idea_id,
                    Idea.status == IdeaStatus.SUBMITTED,
                )
            )
            if idea is None:
                raise IdeaNotFoundError
            stages = list(
                (
                    await session.scalars(
                        select(IdeaApprovalStage).where(
                            IdeaApprovalStage.tenant_id == tenant_id,
                            IdeaApprovalStage.idea_id == idea_id,
                        )
                    )
                ).all()
            )
            if not can_review_edit(
                idea, stages, user_id, await is_submitters_hod(session, idea, user_id)
            ):
                raise IdeaNotFoundError
            return _editable_record(idea).model_copy(update={"edit_mode": "reviewer"})
        correction_reason = await session.scalar(
            select(IdeaApprovalStage.decision_comment)
            .where(
                IdeaApprovalStage.tenant_id == tenant_id,
                IdeaApprovalStage.idea_id == idea_id,
                IdeaApprovalStage.status == "needs_correction",
            )
            .order_by(IdeaApprovalStage.round_number.desc(), IdeaApprovalStage.stage_order.desc())
            .limit(1)
        )
        return _editable_record(idea, correction_reason)


async def delete_draft_idea(
    tenant_id: uuid.UUID, user_id: uuid.UUID, idea_id: uuid.UUID, session: AsyncSession
) -> None:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await repository.get_draft(session, tenant_id, idea_id, user_id)
        if idea is None:
            raise IdeaNotFoundError
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=user_id,
            event_type="idea.draft_deleted",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=f"Deleted draft {idea.reference}.",
            details={"title": idea.title},
        )
        await session.delete(idea)


# Ideas anyone in the workspace can find in the Idea Bank. Drafts, corrections, rejections and
# withdrawals stay private to their owner, approvers and Workspace Admins.
BANK_STATUSES = frozenset(
    {
        IdeaStatus.SUBMITTED,
        IdeaStatus.APPROVED,
        IdeaStatus.CHARTER_IN_PROGRESS,
        IdeaStatus.CHARTER_SUBMITTED,
    }
)


@dataclass(frozen=True)
class BankVisibility:
    """Which Idea Bank fields a viewer may see, derived from the tenant's visibility policy."""

    operational: bool
    narrative: bool
    contributor: bool
    financials: bool

    @classmethod
    def from_policy(cls, policy: IdeaBankPolicy) -> "BankVisibility":
        return cls(
            operational=policy.detail_level in {"operational", "full"},
            narrative=policy.detail_level == "full",
            contributor=True,  # Owner and team names are always shown.
            financials=bool(policy.show_financials),
        )

    @classmethod
    def everything(cls) -> "BankVisibility":
        return cls(operational=True, narrative=True, contributor=True, financials=True)


def bank_entry_fields(
    idea: Idea,
    contributor: str | None,
    category: str | None,
    subcategory: str | None,
    process_area: str | None,
    visibility: BankVisibility,
) -> dict:
    """Idea Bank fields for one idea, with everything the policy hides set to None."""
    operational, full, money = visibility.operational, visibility.narrative, visibility.financials
    return {
        "id": idea.id,
        "reference": idea.reference,
        "title": idea.title,
        "status": idea.status.value,
        "idea_type": idea.idea_type,
        "category": category,
        "submitted_at": idea.submitted_at,
        "contributor": contributor if visibility.contributor else None,
        "subcategory": subcategory if operational else None,
        "process_area": process_area if operational else None,
        "impacts": idea.impacts if operational else None,
        "measure_name": idea.measure_name if operational else None,
        "current_state": idea.current_state if operational else None,
        "baseline_uom": idea.baseline_uom if operational else None,
        "target_state": idea.target_state if operational else None,
        "target_uom": idea.target_uom if operational else None,
        "problem_statement": idea.problem_statement if full else None,
        "business_case": idea.business_case if full else None,
        "impact_comment": idea.impact_comment if full else None,
        "financial_comment": idea.financial_comment if money else None,
        "estimated_annual_saving": idea.estimated_annual_saving if money else None,
        "cost_avoidance": idea.cost_avoidance if money else None,
        "investment_required": idea.investment_required if money else None,
        "financial_currency": idea.financial_currency,
        "estimated_annual_saving_usd": (
            _as_usd(idea.estimated_annual_saving, idea.usd_exchange_rate, idea.financial_currency)
            if money
            else None
        ),
        "cost_avoidance_usd": _as_usd(
            idea.cost_avoidance, idea.usd_exchange_rate, idea.financial_currency
        )
        if money
        else None,
        "investment_required_usd": (
            _as_usd(idea.investment_required, idea.usd_exchange_rate, idea.financial_currency)
            if money
            else None
        ),
        "usd_exchange_rate": idea.usd_exchange_rate if money else None,
        "fx_rate_date": idea.fx_rate_date if money else None,
    }


def can_manage_idea(
    idea: Idea, stages: list[IdeaApprovalStage], user_id: uuid.UUID, roles: list[str]
) -> bool:
    """Owner, any assigned approver, or a Workspace Admin: the people who may open the full record."""
    return (
        idea.submitter_user_id == user_id
        or any(stage.assignee_user_id == user_id for stage in stages)
        or is_workspace_admin(roles)
    )


async def _bank_policy(session: AsyncSession, tenant_id: uuid.UUID) -> IdeaBankPolicy:
    policy = await repository.get_policy(session, tenant_id)
    if policy is None:
        policy = IdeaBankPolicy(tenant_id=tenant_id)
        session.add(policy)
        await session.flush()
    return policy


async def list_idea_bank(tenant_id: uuid.UUID, session: AsyncSession) -> list[IdeaBankEntry]:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        visibility = BankVisibility.from_policy(await _bank_policy(session, tenant_id))
        rows = await repository.list_bank(session, tenant_id)
        teams = await team_names_by_idea(session, tenant_id, [row[0].id for row in rows])
        return [
            IdeaBankEntry(
                **{**bank_entry_fields(*row, visibility), "status": None},
                team=teams.get(row[0].id, []),
            )
            for row in rows
        ]


async def _idea_stage_levels(session: AsyncSession, idea: Idea) -> list[int]:
    if idea.workflow_version_id is None:
        return []
    version = await session.get(WorkflowVersion, idea.workflow_version_id)
    return stage_levels(route_stages(idea, version))


def _level_of(levels: list[int], stage_order: int) -> int:
    return levels[stage_order - 1] if 0 < stage_order <= len(levels) else stage_order


async def get_idea_summary(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    idea_id: uuid.UUID,
    session: AsyncSession,
) -> IdeaSummaryRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        row = await repository.get_summary_row(session, tenant_id, idea_id)
        if row is None:
            raise IdeaNotFoundError
        idea, contributor, category, subcategory, process_area, site, department = row
        stages = list(
            (
                await session.scalars(
                    select(IdeaApprovalStage)
                    .where(
                        IdeaApprovalStage.tenant_id == tenant_id,
                        IdeaApprovalStage.idea_id == idea_id,
                    )
                    .order_by(IdeaApprovalStage.round_number, IdeaApprovalStage.stage_order)
                )
            ).all()
        )
        manager = can_manage_idea(idea, stages, user_id, roles) or (
            idea.status == IdeaStatus.SUBMITTED and await is_submitters_hod(session, idea, user_id)
        )
        if not manager and idea.status not in BANK_STATUSES:
            raise IdeaAccessError
        levels = await _idea_stage_levels(session, idea)
        visibility = (
            BankVisibility.everything()
            if manager
            else BankVisibility.from_policy(await _bank_policy(session, tenant_id))
        )
        teams = await team_names_by_idea(session, tenant_id, [idea.id])
        join_state = await viewer_join_state(session, tenant_id, idea, user_id, roles)
        # Only the owner answers requests to join their team; admins don't act on others' ideas.
        join_requests = (
            await pending_join_requests(session, tenant_id, idea_ids=[idea.id])
            if idea.submitter_user_id == user_id
            else []
        )
        project_id = await session.scalar(
            select(Project.id).where(Project.tenant_id == tenant_id, Project.idea_id == idea.id)
        )
        project_status = await session.scalar(
            select(Project.status).where(Project.tenant_id == tenant_id, Project.idea_id == idea.id)
        )
        people = await team_people_for_idea(session, tenant_id, idea)
        # The decision stamp: approved or rejected, when, and by whom. Only people who manage the
        # idea see it; the Idea Bank is open to everyone and shows the idea itself, not its review.
        decision: str | None = None
        if idea.status in {
            IdeaStatus.APPROVED,
            IdeaStatus.CHARTER_IN_PROGRESS,
            IdeaStatus.CHARTER_SUBMITTED,
        }:
            decision = "approved"
        elif idea.status == IdeaStatus.REJECTED:
            decision = "rejected"
        signed = [stage for stage in stages if stage.actioned_at is not None]
        final = (
            max(signed, key=lambda stage: stage.actioned_at)
            if manager and decision and signed
            else None
        )
        return IdeaSummaryRecord(
            decision=decision if final else None,
            decided_at=final.actioned_at if final else None,
            decided_by=final.assignee_name if final else None,
            decided_stage=final.stage_name if final else None,
            submitter_user_id=idea.submitter_user_id if visibility.contributor else None,
            project_id=project_id if manager else None,
            project_status=project_status,
            people=people,
            **{
                **bank_entry_fields(
                    idea, contributor, category, subcategory, process_area, visibility
                ),
                "status": idea.status.value if manager else None,
            },
            team=teams.get(idea.id, []),
            join_state=join_state,
            join_requests=join_requests,
            site=site if visibility.operational else None,
            department=department if visibility.operational else None,
            approval_journey=[
                IdeaJourneyStage(
                    stage_name=stage.stage_name,
                    status=status,
                    round_number=stage.round_number,
                    stage_order=stage.stage_order,
                    level=_level_of(levels, stage.stage_order),
                )
                for stage, status in collapse_steps(stages)
            ]
            if manager
            else [],
            charter_available=manager
            and idea.status
            in {IdeaStatus.APPROVED, IdeaStatus.CHARTER_IN_PROGRESS, IdeaStatus.CHARTER_SUBMITTED},
            charter_submitted=manager and idea.status == IdeaStatus.CHARTER_SUBMITTED,
            can_manage=manager,
            # Same rule as the attachment endpoints: whoever can open the idea, never a draft.
            can_view_documents=idea.status != IdeaStatus.DRAFT,
            reclassify=ReclassifyState(
                idea_type=idea.idea_type,
                project_category=idea.project_category,
                project_subtype=idea.project_subtype,
                site_id=idea.site_id,
                department_id=idea.department_id,
                category_id=idea.category_id,
                subcategory_id=idea.subcategory_id,
            )
            if can_reclassify(idea, roles)
            else None,
            shows_operational=visibility.operational,
            shows_narrative=visibility.narrative,
            shows_contributor=visibility.contributor,
            shows_financials=visibility.financials,
        )


async def get_catalog(
    tenant_id: uuid.UUID, session: AsyncSession, *, user_id: uuid.UUID | None = None
) -> IdeaSubmissionCatalog:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        if user_id:
            # New ideas start with the person's HR site and department.
            from app.domains.directory.org_sync import refresh_member_from_hr

            await refresh_member_from_hr(session, tenant_id, user_id)
        member = (
            await session.scalar(
                select(Membership).where(
                    Membership.tenant_id == tenant_id, Membership.user_id == user_id
                )
            )
            if user_id
            else None
        )
        grouped: dict[str, list[CatalogItem]] = {
            "site": [],
            "department": [],
            "category": [],
            "subcategory": [],
            "process_area": [],
            "capex_subtype": [],
        }
        items = await repository.get_catalog_items(session, tenant_id)
        department_ids = [item.id for item in items if item.kind == "department"]
        scope_rows = (
            (
                await session.execute(
                    select(DepartmentSite.department_id, DepartmentSite.site_id).where(
                        DepartmentSite.tenant_id == tenant_id,
                        DepartmentSite.department_id.in_(department_ids),
                    )
                )
            ).all()
            if department_ids
            else []
        )
        site_ids_by_department: dict[uuid.UUID, list[uuid.UUID]] = {}
        for department_id, site_id in scope_rows:
            site_ids_by_department.setdefault(department_id, []).append(site_id)
        for item in items:
            grouped[item.kind].append(
                CatalogItem(
                    id=item.id,
                    code=item.code,
                    name=item.name,
                    parent_id=item.parent_id,
                    site_ids=site_ids_by_department.get(item.id, []),
                    applies_to_all_sites=item.applies_to_all_sites,
                    guidance=item.guidance,
                )
            )
        workflow_row = (
            await session.execute(
                select(WorkflowDefinition, WorkflowVersion)
                .join(WorkflowVersion, WorkflowVersion.workflow_id == WorkflowDefinition.id)
                .where(
                    WorkflowDefinition.tenant_id == tenant_id,
                    WorkflowDefinition.is_active.is_(True),
                    WorkflowVersion.tenant_id == tenant_id,
                    WorkflowVersion.status == WorkflowVersionStatus.PUBLISHED,
                )
                .order_by(
                    WorkflowVersion.published_at.desc().nullslast(), WorkflowVersion.version.desc()
                )
                .limit(1)
            )
        ).first()
        approval_contract = None
        if workflow_row:
            definition, version = workflow_row
            group_names = {
                str(group.id): group.name
                for group in (
                    await session.scalars(
                        select(ApproverGroup).where(ApproverGroup.tenant_id == tenant_id)
                    )
                ).all()
            }
            approval_contract = ApprovalContractPreview(
                id=version.id,
                name=definition.name,
                description=definition.description,
                version=version.version,
                stages=[
                    ApprovalStagePreview(
                        key=str(stage.get("key", f"stage_{index + 1}")),
                        name=str(stage.get("name", f"Approval stage {index + 1}")),
                        approver_role=str(stage.get("approver_role", "tenant_admin")),
                        assignee_name=approver_label(stage, group_names),
                        assignee_email=stage.get("assignee_email")
                        if stage.get("source") == "person"
                        else None,
                        assignee_status=stage.get("assignee_status")
                        if stage.get("source") == "person"
                        else None,
                        sla_hours=int(stage.get("sla_hours", 48)),
                        required=bool(stage.get("required", True)),
                        parallel_with_previous=index > 0
                        and bool(stage.get("parallel_with_previous")),
                    )
                    for index, stage in enumerate(version.stages)
                ],
                flow=list(version.flow or []),
            )
        return IdeaSubmissionCatalog(
            sites=grouped["site"],
            departments=grouped["department"],
            categories=grouped["category"],
            subcategories=grouped["subcategory"],
            process_areas=grouped["process_area"],
            capex_subtypes=grouped["capex_subtype"],
            approval_contract=approval_contract,
            default_site_id=member.site_id if member else None,
            default_department_id=member.department_id if member else None,
        )


async def get_idea_bank_policy(
    tenant_id: uuid.UUID, session: AsyncSession
) -> IdeaBankPolicySummary:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        policy = await repository.get_policy(session, tenant_id)
        if policy is None:
            policy = IdeaBankPolicy(tenant_id=tenant_id)
            session.add(policy)
            await session.flush()
        return IdeaBankPolicySummary(
            detail_level=policy.detail_level,
            show_financials=policy.show_financials,
        )


async def update_idea_bank_policy(
    tenant_id: uuid.UUID, command: IdeaBankPolicyCommand, session: AsyncSession
) -> IdeaBankPolicySummary:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        policy = await repository.get_policy(session, tenant_id, lock=True)
        if policy is None:
            policy = IdeaBankPolicy(tenant_id=tenant_id)
            session.add(policy)
        policy.detail_level = command.detail_level
        policy.show_financials = command.show_financials
        await session.flush()
        return IdeaBankPolicySummary(**command.model_dump())


async def get_home_workspace(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> HomeWorkspaceSummary:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        ideas = list(
            (
                await session.scalars(
                    select(Idea)
                    .where(Idea.tenant_id == tenant_id, Idea.submitter_user_id == user_id)
                    .order_by(Idea.updated_at.desc())
                )
            ).all()
        )
        idea_ids = [idea.id for idea in ideas]
        stages = (
            list(
                (
                    await session.scalars(
                        select(IdeaApprovalStage)
                        .where(
                            IdeaApprovalStage.tenant_id == tenant_id,
                            IdeaApprovalStage.idea_id.in_(idea_ids),
                        )
                        .order_by(IdeaApprovalStage.round_number, IdeaApprovalStage.stage_order)
                    )
                ).all()
            )
            if idea_ids
            else []
        )
        current_stage_by_idea: dict[uuid.UUID, str] = {}
        for stage in stages:
            if stage.status == "pending":
                current_stage_by_idea[stage.idea_id] = stage.stage_name
            elif stage.status == "waiting":
                current_stage_by_idea.setdefault(stage.idea_id, stage.stage_name)
        charters = (
            list(
                (
                    await session.scalars(
                        select(ProjectCharter).where(
                            ProjectCharter.tenant_id == tenant_id,
                            ProjectCharter.idea_id.in_(idea_ids),
                        )
                    )
                ).all()
            )
            if idea_ids
            else []
        )
        charter_by_idea = {charter.idea_id: charter for charter in charters}
        correction_reason_by_idea: dict[uuid.UUID, str] = {}
        for stage in stages:
            if stage.status == "needs_correction" and stage.decision_comment:
                correction_reason_by_idea[stage.idea_id] = stage.decision_comment
        approval_rows = (
            await session.execute(
                select(IdeaApprovalStage, Idea, User.display_name)
                .join(Idea, Idea.id == IdeaApprovalStage.idea_id)
                .join(User, User.id == Idea.submitter_user_id)
                .where(
                    IdeaApprovalStage.tenant_id == tenant_id,
                    IdeaApprovalStage.assignee_user_id == user_id,
                    IdeaApprovalStage.status == "pending",
                )
                .order_by(IdeaApprovalStage.due_at.asc().nullslast())
            )
        ).all()
        my_idea_ids = [idea.id for idea in ideas]
        project_by_idea = (
            dict(
                (
                    await session.execute(
                        select(Project.idea_id, Project.id).where(
                            Project.tenant_id == tenant_id, Project.idea_id.in_(my_idea_ids)
                        )
                    )
                ).all()
            )
            if my_idea_ids
            else {}
        )
        join_requests = await pending_join_requests(session, tenant_id, idea_ids=my_idea_ids)
        from app.domains.ideas.endorsements import pending_endorsement_requests

        endorsement_requests = await pending_endorsement_requests(session, tenant_id, user_id)
        return HomeWorkspaceSummary(
            join_requests=join_requests,
            endorsement_requests=[item.model_dump(mode="json") for item in endorsement_requests],
            ideas=[
                HomeIdeaSummary(
                    id=idea.id,
                    reference=idea.reference,
                    title=idea.title or "Untitled draft",
                    idea_type=idea.idea_type,
                    status=idea.status.value,
                    submitted_at=idea.submitted_at,
                    updated_at=idea.updated_at,
                    current_stage=current_stage_by_idea.get(idea.id),
                    project_id=project_by_idea.get(idea.id),
                    charter_available=idea.status
                    in {
                        IdeaStatus.APPROVED,
                        IdeaStatus.CHARTER_IN_PROGRESS,
                        IdeaStatus.CHARTER_SUBMITTED,
                    },
                    charter_status=(
                        "submitted"
                        if charter_by_idea.get(idea.id) and charter_by_idea[idea.id].submitted_at
                        else "draft"
                        if charter_by_idea.get(idea.id)
                        else None
                    ),
                    can_edit_idea=idea.status
                    in {
                        IdeaStatus.DRAFT,
                        IdeaStatus.NEEDS_CORRECTION,
                    },
                    can_delete_draft=idea.status == IdeaStatus.DRAFT,
                    correction_reason=correction_reason_by_idea.get(idea.id),
                )
                for idea in ideas
            ],
            approval_items=[
                ApprovalWorkItem(
                    idea_id=idea.id,
                    reference=idea.reference,
                    title=idea.title,
                    idea_type=idea.idea_type,
                    stage_id=stage.id,
                    stage_name=stage.stage_name,
                    submitted_by=submitter_name,
                    submitted_by_user_id=idea.submitter_user_id,
                    submitted_at=idea.submitted_at,
                    due_at=stage.due_at,
                )
                for stage, idea, submitter_name in approval_rows
            ],
        )


async def get_idea_detail(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    idea_id: uuid.UUID,
    session: AsyncSession,
) -> IdeaDetailRecord:
    site = aliased(ConfigurationItem)
    department = aliased(ConfigurationItem)
    category = aliased(ConfigurationItem)
    subcategory = aliased(ConfigurationItem)
    process_area = aliased(ConfigurationItem)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        row = (
            await session.execute(
                select(
                    Idea,
                    User.display_name,
                    User.email,
                    site.name,
                    department.name,
                    category.name,
                    subcategory.name,
                    process_area.name,
                )
                .join(User, User.id == Idea.submitter_user_id)
                .outerjoin(site, site.id == effective_site_id())
                .outerjoin(department, department.id == Idea.department_id)
                .outerjoin(category, category.id == Idea.category_id)
                .outerjoin(subcategory, subcategory.id == Idea.subcategory_id)
                .outerjoin(process_area, process_area.id == Idea.process_area_id)
                .where(Idea.tenant_id == tenant_id, Idea.id == idea_id)
            )
        ).first()
        if row is None:
            raise IdeaNotFoundError
        (
            idea,
            submitter_name,
            submitter_email,
            site_name,
            department_name,
            category_name,
            subcategory_name,
            process_area_name,
        ) = row
        stages = list(
            (
                await session.scalars(
                    select(IdeaApprovalStage)
                    .where(
                        IdeaApprovalStage.tenant_id == tenant_id,
                        IdeaApprovalStage.idea_id == idea_id,
                    )
                    .order_by(IdeaApprovalStage.round_number, IdeaApprovalStage.stage_order)
                )
            ).all()
        )
        is_submitter = idea.submitter_user_id == user_id
        # The full record ignores the Idea Bank visibility policy, so it is limited to the people who
        # manage the idea. Everyone else reads the policy-filtered summary (get_idea_summary).
        hod = idea.status == IdeaStatus.SUBMITTED and await is_submitters_hod(
            session, idea, user_id
        )
        if not (can_manage_idea(idea, stages, user_id, roles) or hod):
            raise IdeaAccessError
        levels = await _idea_stage_levels(session, idea)
        latest_round = max((stage.round_number for stage in stages), default=0)
        admin = is_workspace_admin(roles)
        # Final approvals stay reversible until the charter is submitted (delivery starts).
        reversible = admin and idea.status in {
            IdeaStatus.SUBMITTED,
            IdeaStatus.REJECTED,
            IdeaStatus.NEEDS_CORRECTION,
            IdeaStatus.APPROVED,
            IdeaStatus.CHARTER_IN_PROGRESS,
        }
        charter = await session.scalar(
            select(ProjectCharter).where(
                ProjectCharter.tenant_id == tenant_id,
                ProjectCharter.idea_id == idea_id,
            )
        )
        charter_available = idea.status in {
            IdeaStatus.APPROVED,
            IdeaStatus.CHARTER_IN_PROGRESS,
            IdeaStatus.CHARTER_SUBMITTED,
        }
        correction_reason = next(
            (
                stage.decision_comment
                for stage in reversed(stages)
                if stage.status == "needs_correction" and stage.decision_comment
            ),
            None,
        )
        return IdeaDetailRecord(
            id=idea.id,
            reference=idea.reference,
            status=idea.status.value,
            idea_type=idea.idea_type,
            project_category=idea.project_category,
            project_subtype=idea.project_subtype,
            title=idea.title,
            submitter_name=submitter_name,
            submitter_email=submitter_email,
            submitter_user_id=idea.submitter_user_id,
            submitted_at=idea.submitted_at,
            updated_at=idea.updated_at,
            site_id=idea.site_id,
            site=site_name,
            department_id=idea.department_id,
            department=department_name,
            category=category_name,
            subcategory=subcategory_name,
            process_area=process_area_name,
            problem_statement=idea.problem_statement,
            business_case=idea.business_case,
            measure_name=idea.measure_name,
            current_state=idea.current_state,
            baseline_uom=idea.baseline_uom,
            target_state=idea.target_state,
            target_uom=idea.target_uom,
            impacts=idea.impacts,
            estimated_annual_saving=idea.estimated_annual_saving,
            cost_avoidance=idea.cost_avoidance,
            investment_required=idea.investment_required,
            financial_currency=idea.financial_currency,
            impact_comment=idea.impact_comment,
            financial_comment=idea.financial_comment,
            estimated_annual_saving_usd=_as_usd(
                idea.estimated_annual_saving, idea.usd_exchange_rate, idea.financial_currency
            ),
            cost_avoidance_usd=_as_usd(
                idea.cost_avoidance, idea.usd_exchange_rate, idea.financial_currency
            ),
            investment_required_usd=_as_usd(
                idea.investment_required, idea.usd_exchange_rate, idea.financial_currency
            ),
            usd_exchange_rate=idea.usd_exchange_rate,
            fx_rate_date=idea.fx_rate_date,
            approval_stages=[
                ApprovalStageRecord(
                    id=stage.id,
                    round_number=stage.round_number,
                    stage_order=stage.stage_order,
                    level=_level_of(levels, stage.stage_order),
                    stage_key=stage.stage_key,
                    stage_name=stage.stage_name,
                    assignee_name=stage.assignee_name,
                    assignee_email=stage.assignee_email,
                    assignee_user_id=stage.assignee_user_id,
                    sequence=stage.sequence,
                    completion=stage.completion,
                    resolution_note=stage.resolution_note,
                    sla_hours=stage.sla_hours,
                    status=stage.status,
                    decision_comment=stage.decision_comment,
                    due_at=stage.due_at,
                    actioned_at=stage.actioned_at,
                    is_actionable=stage.assignee_user_id == user_id and stage.status == "pending",
                    origin=stage.origin,
                    is_reversible=reversible
                    and stage.round_number == latest_round
                    and stage.status in ("approve", "reject", "needs_correction")
                    and (
                        idea.status != IdeaStatus.NEEDS_CORRECTION
                        or stage.status == "needs_correction"
                    ),
                )
                for stage in stages
            ],
            charter_available=charter_available,
            charter=_charter_record(charter) if charter else None,
            project_id=await session.scalar(
                select(Project.id).where(Project.tenant_id == tenant_id, Project.idea_id == idea.id)
            ),
            can_edit_charter=is_submitter
            and charter_available
            and idea.status != IdeaStatus.CHARTER_SUBMITTED,
            can_edit_idea=is_submitter
            and idea.status in {IdeaStatus.DRAFT, IdeaStatus.NEEDS_CORRECTION},
            can_review_edit=can_review_edit(idea, stages, user_id, hod),
            correction_reason=correction_reason,
        )


async def complete_approval(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea, settings: Settings
) -> None:
    """Every step approved: open the charter and project, and tell the submitter."""
    idea.status = IdeaStatus.APPROVED
    submitter = await session.get(User, idea.submitter_user_id)
    # A Workspace Admin may have reversed an earlier final approval: the draft charter written
    # since is kept and reused, so nothing the owner typed is lost.
    charter = await session.scalar(
        select(ProjectCharter).where(
            ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id
        )
    )
    if charter is None:
        charter = prefilled_charter(
            idea,
            leader=submitter,
            kpi_hint=await _subcategory_kpi(session, tenant_id, idea.subcategory_id),
        )
        await _apply_default_facilitator(session, tenant_id, idea, charter)
        session.add(charter)
        await session.flush()
    project = await open_project_for_approved_idea(
        session,
        tenant_id=tenant_id,
        idea_id=idea.id,
        idea_reference=idea.reference,
        charter=charter,
    )
    tenant_record = await session.get(Tenant, tenant_id)
    if submitter and wants_email(submitter, IDEA_PREFERENCE):
        enqueue_email(
            session,
            EmailMessage(
                tenant_id=tenant_id,
                recipient=submitter.email,
                template_key="project_charter_ready",
                subject=f"Your idea {idea.reference} is approved",
                template_data={
                    "recipient_name": submitter.display_name,
                    "tenant_name": tenant_record.name if tenant_record else "your organisation",
                    "idea_reference": idea.reference,
                    "idea_title": idea.title,
                    "action_url": tenant_frontend_url(
                        settings,
                        tenant_record.slug if tenant_record else "",
                        # The charter has its own page on the project opened at approval.
                        f"/projects/{project.id}/charter",
                    ),
                    "action_label": "Complete project charter",
                    **preferences_link(settings, tenant_record.slug if tenant_record else ""),
                },
            ),
            settings,
        )


async def decide_approval_stage(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: ApprovalDecisionCommand,
    settings: Settings,
    session: AsyncSession,
) -> IdeaDetailRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        stage = await session.scalar(
            select(IdeaApprovalStage)
            .where(
                IdeaApprovalStage.tenant_id == tenant_id,
                IdeaApprovalStage.id == stage_id,
                IdeaApprovalStage.idea_id == idea_id,
            )
            .with_for_update()
        )
        if stage is None:
            raise IdeaNotFoundError
        if stage.assignee_user_id != user_id:
            raise IdeaAccessError
        if stage.status != "pending":
            raise IdeaValidationError("This approval item is no longer pending.")
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.status != IdeaStatus.SUBMITTED:
            raise IdeaValidationError("This idea is no longer awaiting approval.")
        unanswered = await unanswered_for(session, idea, user_id, stage.round_number)
        if unanswered and not command.acknowledge_comments:
            raise CommentsNeedReviewError(unanswered)
        now = await transaction_time(session)
        stage.status = command.decision
        stage.decision_comment = command.comment.strip() or None
        stage.actioned_at = now
        returned_to: list[str] = []
        if command.decision == "needs_correction":
            # A correction goes back one level: the approvers below can edit and approve
            # again. Only the first level sends it back to the submitter.
            version = (
                await session.get(WorkflowVersion, idea.workflow_version_id)
                if idea.workflow_version_id
                else None
            )
            returned_to = [
                task.assignee_name or "an approver"
                for task in await return_to_previous_level(session, idea, version, stage, now)
            ]
        if command.decision == "approve":
            step_complete = await complete_task(session, stage, now)
            version = (
                await session.get(WorkflowVersion, idea.workflow_version_id)
                if idea.workflow_version_id
                else None
            )
            more_steps = (
                step_complete
                and version is not None
                and await activate_next_step(
                    session,
                    idea,
                    version,
                    stage.round_number,
                    after_order=stage.stage_order,
                    now=now,
                )
            )
            if step_complete and not more_steps:
                await complete_approval(session, tenant_id, idea, settings)
        elif not returned_to:
            idea.status = (
                IdeaStatus.NEEDS_CORRECTION
                if command.decision == "needs_correction"
                else IdeaStatus.REJECTED
            )
            await close_round(session, stage)
            await notify_submitter_of_decision(session, idea, stage, command.decision, settings)
        action_label = {
            "approve": "approved",
            "needs_correction": (
                f"returned to {', '.join(dict.fromkeys(returned_to))} for correction"
                if returned_to
                else "returned to the submitter for correction"
            ),
            "reject": "rejected",
        }[command.decision]
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type=f"idea.approval_{command.decision}",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=f"{idea.reference} was {action_label} at {stage.stage_name}.",
            details={
                "approval_round": stage.round_number,
                "stage_order": stage.stage_order,
                "stage_name": stage.stage_name,
                "comment": command.comment.strip(),
                "returned_to": list(dict.fromkeys(returned_to)),
                "idea_status": idea.status.value,
            },
        )
        await session.flush()
        await dispatch_approval_notifications(session, idea, settings)
    return await get_idea_detail(tenant_id, user_id, [], idea_id, session)


async def save_project_charter(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    idea_id: uuid.UUID,
    command: ProjectCharterCommand,
    settings: Settings,
    session: AsyncSession,
    *,
    submit: bool = False,
    autosave: bool = False,
) -> ProjectCharterRecord:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.submitter_user_id != user_id:
            raise IdeaAccessError
        if idea.status not in {
            IdeaStatus.APPROVED,
            IdeaStatus.CHARTER_IN_PROGRESS,
            IdeaStatus.CHARTER_SUBMITTED,
        }:
            raise IdeaValidationError("The project charter opens after the idea is fully approved.")
        if idea.status == IdeaStatus.CHARTER_SUBMITTED:
            raise IdeaValidationError("The submitted project charter is read-only.")
        await _validate_catalog(
            session,
            tenant_id,
            IdeaUpsertCommand(site_id=command.site_id, department_id=command.department_id),
        )
        charter = await session.scalar(
            select(ProjectCharter)
            .where(
                ProjectCharter.tenant_id == tenant_id,
                ProjectCharter.idea_id == idea_id,
            )
            .with_for_update()
        )
        if charter is None:
            charter = ProjectCharter(tenant_id=tenant_id, idea_id=idea_id)
            session.add(charter)
        selected_members: list[tuple[Membership, User]] = []
        if command.team_membership_ids:
            selected_members = list(
                (
                    await session.execute(
                        select(Membership, User)
                        .join(User, User.id == Membership.user_id)
                        .where(
                            Membership.tenant_id == tenant_id,
                            Membership.id.in_(command.team_membership_ids),
                            Membership.status == MembershipStatus.ACTIVE,
                        )
                        .order_by(User.display_name)
                    )
                ).all()
            )
        valid_membership_ids = [membership.id for membership, _ in selected_members]
        # Action items and the monthly tracker move to delivery; keep what exists unless sent.
        payload = command.model_dump(
            exclude={
                field
                for field in ("action_items", "monthly_tracking", "milestone_plan")
                if field not in command.model_fields_set
            }
        )
        if "milestone_plan" in payload:
            # JSONB needs plain JSON values (no dates, decimals or UUIDs).
            payload["milestone_plan"] = [
                milestone.model_dump(mode="json") for milestone in command.milestone_plan
            ]
        for role in ("sponsor", "leader"):
            person_id = payload.get(f"{role}_user_id")
            if person_id is None:
                continue
            person = await _active_member_user(session, tenant_id, person_id)
            if person is None:
                raise IdeaValidationError(f"Choose an active workspace member as the {role}.")
            payload[role] = person.display_name
        payload["team_membership_ids"] = valid_membership_ids
        if selected_members:
            selected_names = [user.display_name for _, user in selected_members]
            payload["team_members"] = list(dict.fromkeys([*selected_names, *command.team_members]))
        for field, value in payload.items():
            setattr(charter, field, value)
        invitations_queued = 0
        invitations_skipped = len(command.team_membership_ids) - len(valid_membership_ids)
        if submit:
            # Site and department are only required once the workspace has set them up.
            has_sites = await _has_active_catalog_items(session, tenant_id, "site")
            has_departments = await _has_active_catalog_items(session, tenant_id, "department")
            required = {
                "sponsor or facilitator": command.sponsor.strip(),
                "project or team leader": command.leader.strip(),
                "department": command.department_id if has_departments else True,
                "site": command.site_id if has_sites else True,
                "start date": command.start_date,
                "target completion": command.target_completion_date,
                "KPI or metric": command.kpi_name.strip(),
                # Kaizens and projects both state their scope and objective.
                "in scope": command.in_scope.strip(),
                "out of scope": command.out_of_scope.strip(),
                "SMART objective": command.objective.strip(),
            }
            missing = [label for label, value in required.items() if not value]
            if missing:
                raise IdeaValidationError(
                    f"Complete the charter before submission: {', '.join(missing)}."
                )
            plan = [CharterMilestone.model_validate(item) for item in charter.milestone_plan or []]
            problems = milestone_plan_problems(
                plan, command.start_date, command.target_completion_date, command.benefit_type
            )
            if problems:
                raise IdeaValidationError(f"Fix the milestone plan: {' '.join(problems)}")
            charter.submitted_at = datetime.now(UTC)
            idea.status = IdeaStatus.CHARTER_SUBMITTED
            await session.flush()
            project = await create_project_from_submitted_charter(
                session,
                tenant_id=tenant_id,
                idea_id=idea.id,
                idea_reference=idea.reference,
                submitter_user_id=idea.submitter_user_id,
                charter=charter,
            )
            tenant_record = await session.get(Tenant, tenant_id)
            invitations_queued = await assign_project_team(
                session,
                settings=settings,
                tenant_id=tenant_id,
                tenant_name=tenant_record.name if tenant_record else "your organisation",
                tenant_slug=tenant_record.slug if tenant_record else "",
                project=project,
                idea=idea,
                members=selected_members,
            )
            await create_baseline_milestones(
                session,
                tenant_id=tenant_id,
                project=project,
                plan=plan,
                start_date=command.start_date,
                allowed_owner_ids={
                    idea.submitter_user_id,
                    *(user.id for _, user in selected_members),
                    *([charter.leader_user_id] if charter.leader_user_id else []),
                },
            )
        elif idea.status == IdeaStatus.APPROVED:
            idea.status = IdeaStatus.CHARTER_IN_PROGRESS
        if autosave and not submit:
            await session.flush()
            await session.refresh(charter)
            return _charter_record(charter)
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type="charter.submitted" if submit else "charter.saved",
            entity_type="project_charter",
            entity_id=charter.id,
            entity_reference=idea.reference,
            summary=(
                f"Submitted the project charter for {idea.reference}."
                if submit
                else f"Saved the project charter for {idea.reference}."
            ),
            details={"idea_id": str(idea.id)},
        )
        await session.flush()
        await session.refresh(charter)
        return _charter_record(charter).model_copy(
            update={
                "team_invitations_queued": invitations_queued,
                "team_invitations_skipped": invitations_skipped,
            }
        )


# --- Teams and requests to join -------------------------------------------------------------

# Ideas people may ask to join: approved and heading into, or already in, delivery.
JOINABLE_STATUSES = frozenset(
    {IdeaStatus.APPROVED, IdeaStatus.CHARTER_IN_PROGRESS, IdeaStatus.CHARTER_SUBMITTED}
)
ACTIVE_TEAM_STATUSES = ("invited", "accepted")


class JoinRequestError(Exception):
    """A request to join that cannot be made or decided; the message is safe to show."""


async def team_people_for_idea(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea
) -> list[TeamPerson]:
    """The owner, then charter team, then project team: people with accounts carry their user
    id and photo version so the page can show their photo; typed-in names come last."""
    user_ids: list[uuid.UUID] = [idea.submitter_user_id]
    typed_names: list[str] = []
    charter = await session.scalar(
        select(ProjectCharter).where(
            ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id
        )
    )
    if charter is not None and charter.team_membership_ids:
        user_ids.extend(
            (
                await session.scalars(
                    select(Membership.user_id).where(
                        Membership.tenant_id == tenant_id,
                        Membership.id.in_(charter.team_membership_ids),
                    )
                )
            ).all()
        )
    elif charter is not None:
        typed_names.extend(name for name in charter.team_members if name.strip())
    user_ids.extend(
        (
            await session.scalars(
                select(ProjectTeamMember.user_id)
                .join(Project, Project.id == ProjectTeamMember.project_id)
                .where(
                    Project.tenant_id == tenant_id,
                    Project.idea_id == idea.id,
                    ProjectTeamMember.status.in_(ACTIVE_TEAM_STATUSES),
                )
                .order_by(ProjectTeamMember.invited_at)
            )
        ).all()
    )
    ordered = list(dict.fromkeys(user_ids))
    users = {
        row.id: row
        for row in (
            await session.execute(
                select(User.id, User.display_name, User.avatar_updated_at).where(
                    User.id.in_(ordered)
                )
            )
        ).all()
    }
    people = [
        TeamPerson(
            user_id=user_id,
            name=users[user_id].display_name,
            role="owner" if user_id == idea.submitter_user_id else "member",
            photo_version=int(users[user_id].avatar_updated_at.timestamp())
            if users[user_id].avatar_updated_at
            else None,
        )
        for user_id in ordered
        if user_id in users
    ]
    known = {person.name for person in people}
    people.extend(
        TeamPerson(name=name, role="member")
        for name in dict.fromkeys(typed_names)
        if name not in known
    )
    return people


async def team_names_by_idea(
    session: AsyncSession, tenant_id: uuid.UUID, idea_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """Charter team names, then project team names, de-duplicated in order, for each idea."""
    if not idea_ids:
        return {}
    teams: dict[uuid.UUID, list[str]] = {}
    for idea_id, names in (
        await session.execute(
            select(ProjectCharter.idea_id, ProjectCharter.team_members).where(
                ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id.in_(idea_ids)
            )
        )
    ).all():
        teams.setdefault(idea_id, []).extend(name for name in names if name.strip())
    for idea_id, name in (
        await session.execute(
            select(Project.idea_id, ProjectTeamMember.name_snapshot)
            .join(ProjectTeamMember, ProjectTeamMember.project_id == Project.id)
            .where(
                Project.tenant_id == tenant_id,
                Project.idea_id.in_(idea_ids),
                ProjectTeamMember.status.in_(ACTIVE_TEAM_STATUSES),
            )
            .order_by(ProjectTeamMember.invited_at)
        )
    ).all():
        teams.setdefault(idea_id, []).append(name)
    return {idea_id: list(dict.fromkeys(names)) for idea_id, names in teams.items()}


async def _active_membership(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> Membership | None:
    return await session.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.status == MembershipStatus.ACTIVE,
        )
    )


async def _is_team_member(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea, user_id: uuid.UUID
) -> bool:
    membership = await _active_membership(session, tenant_id, user_id)
    if membership is not None:
        team_ids = await session.scalar(
            select(ProjectCharter.team_membership_ids).where(
                ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id
            )
        )
        if team_ids and membership.id in team_ids:
            return True
    on_project = await session.scalar(
        select(ProjectTeamMember.id)
        .join(Project, Project.id == ProjectTeamMember.project_id)
        .where(
            Project.tenant_id == tenant_id,
            Project.idea_id == idea.id,
            ProjectTeamMember.user_id == user_id,
            ProjectTeamMember.status.in_(ACTIVE_TEAM_STATUSES),
        )
        .limit(1)
    )
    return on_project is not None


def join_state_for(
    *,
    is_owner: bool,
    is_member: bool,
    has_pending: bool,
    joinable: bool,
    may_contribute: bool,
) -> JoinState:
    """The viewer's relationship to an idea's team, in priority order."""
    if is_owner:
        return "owner"
    if is_member:
        return "member"
    if has_pending:
        return "pending"
    if not joinable:
        return "closed"
    if not may_contribute:
        return "not_allowed"
    return "available"


async def viewer_join_state(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea, user_id: uuid.UUID, roles: list[str]
) -> JoinState:
    pending = await session.scalar(
        select(IdeaJoinRequest.id).where(
            IdeaJoinRequest.tenant_id == tenant_id,
            IdeaJoinRequest.idea_id == idea.id,
            IdeaJoinRequest.requester_user_id == user_id,
            IdeaJoinRequest.status == JoinRequestStatus.PENDING.value,
        )
    )
    return join_state_for(
        is_owner=idea.submitter_user_id == user_id,
        is_member=await _is_team_member(session, tenant_id, idea, user_id),
        has_pending=pending is not None,
        joinable=idea.status in JOINABLE_STATUSES,
        may_contribute=can_contribute(roles),
    )


async def pending_join_requests(
    session: AsyncSession, tenant_id: uuid.UUID, *, idea_ids: list[uuid.UUID]
) -> list[JoinRequestRecord]:
    if not idea_ids:
        return []
    rows = (
        await session.execute(
            select(IdeaJoinRequest, Idea.reference, Idea.title, User.display_name, User.email)
            .join(Idea, Idea.id == IdeaJoinRequest.idea_id)
            .join(User, User.id == IdeaJoinRequest.requester_user_id)
            .where(
                IdeaJoinRequest.tenant_id == tenant_id,
                IdeaJoinRequest.idea_id.in_(idea_ids),
                IdeaJoinRequest.status == JoinRequestStatus.PENDING.value,
            )
            .order_by(IdeaJoinRequest.created_at)
        )
    ).all()
    return [
        JoinRequestRecord(
            id=request.id,
            idea_id=request.idea_id,
            idea_reference=reference,
            idea_title=title,
            requester_name=name,
            requester_email=email,
            requester_user_id=request.requester_user_id,
            message=request.message,
            status=request.status,
            created_at=request.created_at,
        )
        for request, reference, title, name, email in rows
    ]


async def request_to_join(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    idea_id: uuid.UUID,
    command: JoinRequestCommand,
    session: AsyncSession,
) -> JoinState:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id)
        )
        if idea is None:
            raise IdeaNotFoundError
        state = await viewer_join_state(session, tenant_id, idea, user_id, roles)
        if state != "available":
            raise JoinRequestError(
                {
                    "owner": "You already own this idea.",
                    "member": "You're already on this team.",
                    "pending": "You've already asked to join. The owner will reply soon.",
                    "closed": "You can ask to join once the idea is approved.",
                    "not_allowed": "Viewers can't join improvement teams.",
                }[state]
            )
        membership = await _active_membership(session, tenant_id, user_id)
        if membership is None:
            raise IdeaAccessError
        request = IdeaJoinRequest(
            tenant_id=tenant_id,
            idea_id=idea.id,
            requester_user_id=user_id,
            membership_id=membership.id,
            message=command.message.strip(),
        )
        session.add(request)
        await session.flush()
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=idea.submitter_user_id,
            event_type="idea.join_requested",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=f"Asked to join the team for {idea.reference}.",
            details={"request_id": str(request.id)},
        )
        return "pending"


async def withdraw_join_request(
    tenant_id: uuid.UUID, user_id: uuid.UUID, idea_id: uuid.UUID, session: AsyncSession
) -> None:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        request = await session.scalar(
            select(IdeaJoinRequest)
            .where(
                IdeaJoinRequest.tenant_id == tenant_id,
                IdeaJoinRequest.idea_id == idea_id,
                IdeaJoinRequest.requester_user_id == user_id,
                IdeaJoinRequest.status == JoinRequestStatus.PENDING.value,
            )
            .with_for_update()
        )
        if request is None:
            raise IdeaNotFoundError
        request.status = JoinRequestStatus.WITHDRAWN.value
        request.decided_at = datetime.now(UTC)


async def decide_join_request(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    idea_id: uuid.UUID,
    request_id: uuid.UUID,
    *,
    accept: bool,
    session: AsyncSession,
) -> None:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None:
            raise IdeaNotFoundError
        if idea.submitter_user_id != user_id:
            raise IdeaAccessError
        request = await session.scalar(
            select(IdeaJoinRequest)
            .where(
                IdeaJoinRequest.tenant_id == tenant_id,
                IdeaJoinRequest.idea_id == idea_id,
                IdeaJoinRequest.id == request_id,
            )
            .with_for_update()
        )
        if request is None:
            raise IdeaNotFoundError
        if request.status != JoinRequestStatus.PENDING.value:
            raise JoinRequestError("This request has already been answered.")
        requester = await session.get(User, request.requester_user_id)
        membership = await session.get(Membership, request.membership_id)
        if accept:
            if idea.status not in JOINABLE_STATUSES:
                raise JoinRequestError("This idea is no longer taking new team members.")
            if (
                requester is None
                or membership is None
                or membership.status != MembershipStatus.ACTIVE
            ):
                raise JoinRequestError("This person no longer has access to the workspace.")
            await _add_to_team(session, tenant_id, idea, membership, requester)
        request.status = (
            JoinRequestStatus.ACCEPTED if accept else JoinRequestStatus.DECLINED
        ).value
        request.decided_by_user_id = user_id
        request.decided_at = datetime.now(UTC)
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            subject_user_id=request.requester_user_id,
            event_type="idea.join_accepted" if accept else "idea.join_declined",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=(
                f"{'Added' if accept else 'Declined'} "
                f"{requester.display_name if requester else 'a colleague'} "
                f"{'to' if accept else 'for'} the team for {idea.reference}."
            ),
            details={"request_id": str(request.id)},
        )


async def _add_to_team(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea, membership: Membership, user: User
) -> None:
    """Charter team before delivery starts; the project team once the charter is submitted."""
    if idea.status == IdeaStatus.CHARTER_SUBMITTED:
        project = await session.scalar(
            select(Project).where(Project.tenant_id == tenant_id, Project.idea_id == idea.id)
        )
        if project is None:
            raise JoinRequestError("The project for this idea could not be found.")
        existing = await session.scalar(
            select(ProjectTeamMember).where(
                ProjectTeamMember.project_id == project.id,
                ProjectTeamMember.membership_id == membership.id,
            )
        )
        now = datetime.now(UTC)
        if existing is None:
            session.add(
                ProjectTeamMember(
                    tenant_id=tenant_id,
                    project_id=project.id,
                    membership_id=membership.id,
                    user_id=user.id,
                    name_snapshot=user.display_name,
                    email_snapshot=user.email,
                    status="accepted",
                    invited_at=now,
                    responded_at=now,
                )
            )
        else:
            existing.status, existing.responded_at = "accepted", now
        return
    charter = await session.scalar(
        select(ProjectCharter)
        .where(ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id)
        .with_for_update()
    )
    if charter is None:
        charter = ProjectCharter(tenant_id=tenant_id, idea_id=idea.id)
        session.add(charter)
    if membership.id not in (charter.team_membership_ids or []):
        charter.team_membership_ids = [*(charter.team_membership_ids or []), membership.id]
    names = list(charter.team_members or [])
    if user.display_name not in names:
        charter.team_members = [*names, user.display_name]


# --- Project charter ---------------------------------------------------------------------------


def benefit_type_for(saving: Decimal | None, avoidance: Decimal | None) -> str:
    """The charter's benefit type, read from the money the idea estimated."""
    has_saving, has_avoidance = bool(saving and saving > 0), bool(avoidance and avoidance > 0)
    if has_saving and has_avoidance:
        return "both"
    if has_saving:
        return "cost_saving"
    if has_avoidance:
        return "cost_avoidance"
    return "kpi_only"


async def _apply_default_facilitator(
    session: AsyncSession, tenant_id: uuid.UUID, idea: Idea, charter: ProjectCharter
) -> None:
    """A Kaizen's OE Lead / Facilitator starts as the administrator's default for its site."""
    if idea.idea_type != "kaizen" or charter.sponsor.strip() or charter.sponsor_user_id:
        return
    facilitator = await default_oe_lead(session, tenant_id, charter.site_id or idea.site_id)
    if facilitator is not None:
        charter.sponsor = facilitator.display_name
        charter.sponsor_user_id = facilitator.id


def prefilled_charter(idea: Idea, *, leader: User | None, kpi_hint: str) -> ProjectCharter:
    """A draft charter that reuses everything the approved idea already told us."""
    return ProjectCharter(
        tenant_id=idea.tenant_id,
        idea_id=idea.id,
        sponsor="",
        leader=leader.display_name if leader else "",
        leader_user_id=leader.id if leader else None,
        department_id=idea.department_id,
        site_id=idea.site_id,
        target_completion_date=idea.target_completion_date,
        impact_areas=list(idea.impacts or []),
        benefit_type=benefit_type_for(idea.estimated_annual_saving, idea.cost_avoidance),
        kpi_name=(idea.measure_name.strip() or kpi_hint)[:160],
        budget_approved=idea.investment_required,
        team_members=[],
        team_membership_ids=[],
        action_items=[],
        monthly_tracking=[],
    )


async def _subcategory_kpi(
    session: AsyncSession, tenant_id: uuid.UUID, subcategory_id: uuid.UUID | None
) -> str:
    if subcategory_id is None:
        return ""
    guidance = await session.scalar(
        select(ConfigurationItem.guidance).where(
            ConfigurationItem.tenant_id == tenant_id, ConfigurationItem.id == subcategory_id
        )
    )
    return str((guidance or {}).get("kpi") or "")


async def _active_member_user(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> User | None:
    return await session.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(
            User.id == user_id,
            Membership.tenant_id == tenant_id,
            Membership.status == MembershipStatus.ACTIVE,
        )
    )


async def get_charter_workspace(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    project_id: uuid.UUID,
    session: AsyncSession,
) -> CharterWorkspaceRecord:
    """Everything the charter page needs: the charter, the approved idea it builds on, and rights."""
    site = aliased(ConfigurationItem)
    department = aliased(ConfigurationItem)
    category = aliased(ConfigurationItem)
    subcategory = aliased(ConfigurationItem)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        row = (
            await session.execute(
                select(
                    Project,
                    Idea,
                    ProjectCharter,
                    User.display_name,
                    site.name,
                    department.name,
                    category.name,
                    subcategory.name,
                    subcategory.guidance,
                )
                .join(Idea, Idea.id == Project.idea_id)
                .join(ProjectCharter, ProjectCharter.idea_id == Idea.id)
                .join(User, User.id == Idea.submitter_user_id)
                .outerjoin(site, site.id == effective_site_id())
                .outerjoin(department, department.id == Idea.department_id)
                .outerjoin(category, category.id == Idea.category_id)
                .outerjoin(subcategory, subcategory.id == Idea.subcategory_id)
                .where(Project.tenant_id == tenant_id, Project.id == project_id)
            )
        ).one_or_none()
        if row is None:
            raise IdeaNotFoundError
        (
            project,
            idea,
            charter,
            submitter_name,
            site_name,
            department_name,
            category_name,
            subcategory_name,
            guidance,
        ) = row
        visible = await visible_idea_ids(session, tenant_id, user_id, roles)
        if visible is not None and idea.id not in visible:
            raise IdeaNotFoundError
        # Kaizen drafts from before the default was set pick it up the first time they open.
        if idea.status != IdeaStatus.CHARTER_SUBMITTED:
            await _apply_default_facilitator(session, tenant_id, idea, charter)
        return CharterWorkspaceRecord(
            project_id=project.id,
            project_reference=project.reference,
            project_status=project.status,
            can_edit=idea.submitter_user_id == user_id and charter.submitted_at is None,
            charter=_charter_record(charter),
            idea=CharterIdeaContext(
                id=idea.id,
                reference=idea.reference,
                title=idea.title,
                idea_type=idea.idea_type,
                project_subtype=idea.project_subtype,
                submitter_name=submitter_name,
                submitter_user_id=idea.submitter_user_id,
                site_id=idea.site_id,
                site=site_name,
                department_id=idea.department_id,
                department=department_name,
                category=category_name,
                subcategory=subcategory_name,
                impacts=list(idea.impacts or []),
                measure_name=idea.measure_name,
                current_state=idea.current_state,
                baseline_uom=idea.baseline_uom,
                target_state=idea.target_state,
                target_uom=idea.target_uom,
                target_completion_date=idea.target_completion_date,
                estimated_annual_saving=idea.estimated_annual_saving,
                cost_avoidance=idea.cost_avoidance,
                investment_required=idea.investment_required,
                financial_currency=idea.financial_currency,
                kpi_hint=str((guidance or {}).get("kpi") or ""),
                suggested_benefit_type=benefit_type_for(
                    idea.estimated_annual_saving, idea.cost_avoidance
                ),
            ),
        )


async def _has_active_catalog_items(session: AsyncSession, tenant_id: uuid.UUID, kind: str) -> bool:
    count = await session.scalar(
        select(func.count(ConfigurationItem.id)).where(
            ConfigurationItem.tenant_id == tenant_id,
            ConfigurationItem.kind == kind,
            ConfigurationItem.is_active.is_(True),
        )
    )
    return bool(count)


def milestone_plan_problems(
    plan: list[CharterMilestone], start: date | None, target: date | None, benefit_type: str
) -> list[str]:
    """Plain-language reasons a charter's milestone plan can't be submitted yet."""
    if not plan:
        return ["Add at least one milestone."]
    problems: list[str] = []
    if any(not milestone.title.strip() for milestone in plan):
        problems.append("Every milestone needs a title.")
    if any(milestone.due_date is None for milestone in plan):
        problems.append("Every milestone needs a due date.")
    outside = [
        milestone.title or "Untitled"
        for milestone in plan
        if milestone.due_date
        and ((start and milestone.due_date < start) or (target and milestone.due_date > target))
    ]
    if outside:
        problems.append(f"Due dates must fall within the charter dates ({', '.join(outside)}).")
    # Benefit tracking opens when every milestone is complete, so no milestone marks it.
    return problems
