import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, status

from app.domains.ideas.approval_actions import (
    AddApproverCommand,
    ReverseDecisionCommand,
    add_approver,
    reverse_approval_decision,
    review_edit_idea,
)
from app.domains.ideas.charter_defaults import (
    CharterDefaults,
    CharterDefaultsCommand,
    CharterDefaultsError,
    get_charter_defaults,
    update_charter_defaults,
)
from app.domains.ideas.comments import (
    CommentCommand,
    CommentForbiddenError,
    CommentNotFoundError,
    CommentThread,
    get_comment_thread,
    post_comment,
)
from app.domains.ideas.controllers import (
    CommentsNeedReviewError,
    IdeaAccessError,
    IdeaNotFoundError,
    IdeaValidationError,
    JoinRequestError,
    decide_approval_stage,
    decide_join_request,
    delete_draft_idea,
    get_catalog,
    get_editable_idea,
    get_home_workspace,
    get_idea_bank_policy,
    get_idea_detail,
    get_idea_summary,
    list_idea_bank,
    request_to_join,
    resubmit_idea,
    save_idea,
    save_project_charter,
    submit_idea,
    update_idea_bank_policy,
    withdraw_join_request,
)
from app.domains.ideas.dashboard import Dashboard, DashboardFilterError, get_dashboard
from app.domains.ideas.delegation import delegate_approval, search_delegates
from app.domains.ideas.endorsements import (
    EndorsementAccessError,
    EndorsementNotFoundError,
    EndorsementPanel,
    EndorsementRequestCommand,
    EndorsementResponseCommand,
    EndorsementRuleError,
    get_endorsements,
    request_endorsements,
    respond_to_endorsement,
    withdraw_endorsement_request,
)
from app.domains.ideas.fx import ExchangeRateUnavailableError, get_inr_usd_rate
from app.domains.ideas.leaderboard import IdeaType as LeaderboardIdeaType
from app.domains.ideas.leaderboard import Leaderboard, Quarter, get_leaderboard
from app.domains.ideas.reclassify import ReclassifyAccessError, ReclassifyError, reclassify_idea
from app.domains.ideas.schemas import (
    ApprovalDecisionCommand,
    DelegateApprovalCommand,
    DelegateCandidate,
    EditableIdeaRecord,
    ExchangeRateRecord,
    HomeWorkspaceSummary,
    IdeaBankEntry,
    IdeaBankPolicyCommand,
    IdeaBankPolicySummary,
    IdeaDetailRecord,
    IdeaReclassifyCommand,
    IdeaRecord,
    IdeaSubmissionCatalog,
    IdeaSummaryRecord,
    IdeaUpsertCommand,
    JoinRequestCommand,
    ProjectCharterCommand,
    ProjectCharterRecord,
)
from app.domains.identity.dependencies import (
    AuthenticatedIdentity,
    ContributorIdentity,
    SessionDependency,
    SettingsDependency,
    TenantAdminIdentity,
    TenantDependency,
)

router = APIRouter(prefix="/ideas", tags=["ideas"])
admin_router = APIRouter(prefix="/admin/configuration", tags=["tenant configuration"])


@router.get("", response_model=list[IdeaBankEntry])
async def get_ideas(
    _: AuthenticatedIdentity, tenant: TenantDependency, session: SessionDependency
) -> list[IdeaBankEntry]:
    return await list_idea_bank(tenant.tenant_id, session)


@router.get("/submission-catalog", response_model=IdeaSubmissionCatalog)
async def get_idea_submission_catalog(
    identity: AuthenticatedIdentity, tenant: TenantDependency, session: SessionDependency
) -> IdeaSubmissionCatalog:
    return await get_catalog(tenant.tenant_id, session, user_id=identity.user.id)


@router.get("/home-summary", response_model=HomeWorkspaceSummary)
async def read_home_workspace(
    identity: AuthenticatedIdentity, tenant: TenantDependency, session: SessionDependency
) -> HomeWorkspaceSummary:
    return await get_home_workspace(tenant.tenant_id, identity.user.id, session)


@router.get("/exchange-rate", response_model=ExchangeRateRecord)
async def read_exchange_rate(
    _: AuthenticatedIdentity, settings: SettingsDependency
) -> ExchangeRateRecord:
    try:
        return await get_inr_usd_rate(settings)
    except ExchangeRateUnavailableError as error:
        raise HTTPException(
            status_code=503,
            detail="USD conversion is temporarily unavailable. INR values can still be saved.",
        ) from error


@router.get("/dashboard", response_model=Dashboard)
async def read_dashboard(
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    financial_year: int | None = Query(default=None, ge=2000, le=2100),
    site_id: uuid.UUID | None = None,
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
) -> Dashboard:
    """Organisation dashboard for Home: a financial year, optionally one site and one month."""
    try:
        return await get_dashboard(
            tenant.tenant_id,
            identity.roles,
            session,
            financial_year=financial_year,
            site_id=site_id,
            month=month,
        )
    except DashboardFilterError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("/leaderboard", response_model=Leaderboard)
async def read_leaderboard(
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    financial_year: int | None = Query(default=None, ge=2000, le=2100),
    quarter: Quarter = "all",
    idea_type: LeaderboardIdeaType = "all",
) -> Leaderboard:
    return await get_leaderboard(
        tenant.tenant_id,
        identity.user.id,
        identity.roles,
        session,
        financial_year=financial_year,
        quarter=quarter,
        idea_type=idea_type,
    )


@router.get("/{idea_id}/edit", response_model=EditableIdeaRecord)
async def read_editable_idea(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> EditableIdeaRecord:
    try:
        return await get_editable_idea(tenant.tenant_id, identity.user.id, idea_id, session)
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Editable idea not found.") from error


@router.get("/{idea_id}/summary", response_model=IdeaSummaryRecord)
async def read_idea_summary(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaSummaryRecord:
    try:
        return await get_idea_summary(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="This idea is not shared in the Idea Bank."
        ) from error


@router.post("/{idea_id}/join-requests", status_code=status.HTTP_201_CREATED)
async def ask_to_join_idea(
    idea_id: uuid.UUID,
    command: JoinRequestCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> dict[str, str]:
    try:
        state = await request_to_join(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, command, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(status_code=403, detail="You can't join this team.") from error
    except JoinRequestError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"join_state": state}


@router.delete("/{idea_id}/join-requests/mine", status_code=status.HTTP_204_NO_CONTENT)
async def withdraw_my_join_request(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> None:
    try:
        await withdraw_join_request(tenant.tenant_id, identity.user.id, idea_id, session)
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="No open request to withdraw.") from error


@router.post(
    "/{idea_id}/join-requests/{request_id}/{decision}", status_code=status.HTTP_204_NO_CONTENT
)
async def answer_join_request(
    idea_id: uuid.UUID,
    request_id: uuid.UUID,
    decision: Literal["accept", "decline"],
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> None:
    try:
        await decide_join_request(
            tenant.tenant_id,
            identity.user.id,
            identity.roles,
            idea_id,
            request_id,
            accept=decision == "accept",
            session=session,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Request not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only the idea's owner can answer requests to join."
        ) from error
    except JoinRequestError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/reclassify")
async def post_reclassify_idea(
    idea_id: uuid.UUID,
    command: IdeaReclassifyCommand,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> dict[str, list[dict[str, str]]]:
    """A Workspace Admin corrects an idea's type, site, department or category, with a reason."""
    try:
        changes = await reclassify_idea(
            tenant_id=tenant.tenant_id,
            actor=identity,
            roles=identity.roles,
            idea_id=idea_id,
            command=command,
            settings=settings,
            session=session,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except ReclassifyAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only Workspace Admins can reclassify a submitted idea."
        ) from error
    except ReclassifyError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"changes": changes}


@router.get("/{idea_id}/endorsements", response_model=EndorsementPanel)
async def read_endorsements(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> EndorsementPanel:
    try:
        return await get_endorsements(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, session
        )
    except EndorsementNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except EndorsementAccessError as error:
        raise HTTPException(status_code=403, detail="You can't see this idea.") from error


@router.post("/{idea_id}/endorsements", status_code=status.HTTP_201_CREATED)
async def ask_for_endorsements(
    idea_id: uuid.UUID,
    command: EndorsementRequestCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> dict[str, int]:
    try:
        asked = await request_endorsements(
            tenant.tenant_id, identity.user.id, idea_id, command, settings, session
        )
    except EndorsementNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except EndorsementAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only the idea's owner can ask for endorsements."
        ) from error
    except EndorsementRuleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return {"asked": asked}


@router.post("/{idea_id}/endorsements/{endorsement_id}/respond", status_code=204)
async def answer_endorsement(
    idea_id: uuid.UUID,
    endorsement_id: uuid.UUID,
    command: EndorsementResponseCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> None:
    try:
        await respond_to_endorsement(
            tenant.tenant_id, identity.user.id, idea_id, endorsement_id, command, session
        )
    except EndorsementNotFoundError as error:
        raise HTTPException(status_code=404, detail="Request not found.") from error
    except EndorsementAccessError as error:
        raise HTTPException(
            status_code=403, detail="This request isn't addressed to you."
        ) from error
    except EndorsementRuleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete("/{idea_id}/endorsements/{endorsement_id}", status_code=204)
async def withdraw_endorsement(
    idea_id: uuid.UUID,
    endorsement_id: uuid.UUID,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> None:
    try:
        await withdraw_endorsement_request(
            tenant.tenant_id, identity.user.id, idea_id, endorsement_id, session
        )
    except EndorsementNotFoundError as error:
        raise HTTPException(status_code=404, detail="Request not found.") from error
    except EndorsementAccessError as error:
        raise HTTPException(status_code=403, detail="Only the idea's owner can do that.") from error
    except EndorsementRuleError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{idea_id}", response_model=IdeaDetailRecord)
async def read_idea_detail(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    try:
        return await get_idea_detail(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="You do not have access to this idea."
        ) from error


@router.get("/{idea_id}/approvals/{stage_id}/delegates", response_model=list[DelegateCandidate])
async def get_delegates(
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    query: Annotated[str, Query(max_length=120)] = "",
) -> list[DelegateCandidate]:
    """People the assigned approver can delegate this task to."""
    try:
        return await search_delegates(
            tenant.tenant_id, identity.user.id, idea_id, stage_id, query, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approval item not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="This approval item is assigned to another person."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/approvals/{stage_id}/delegate", response_model=IdeaDetailRecord)
async def post_delegate(
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: DelegateApprovalCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    try:
        return await delegate_approval(
            tenant.tenant_id, identity.user.id, idea_id, stage_id, command, settings, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approval item not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="This approval item is assigned to another person."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/approvals/{stage_id}/add-approver", response_model=IdeaDetailRecord)
async def post_add_approver(
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: AddApproverCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    """The assigned approver brings someone else into their step; both must approve."""
    try:
        return await add_approver(
            tenant.tenant_id, identity.user.id, idea_id, stage_id, command, settings, session
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approval item not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="This approval item is assigned to another person."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/approvals/{stage_id}/reverse", response_model=IdeaDetailRecord)
async def post_reverse_decision(
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: ReverseDecisionCommand,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    """A Workspace Admin reverses an approval decision, with a reason."""
    try:
        return await reverse_approval_decision(
            tenant.tenant_id,
            identity.user.id,
            identity.roles,
            idea_id,
            stage_id,
            command,
            settings,
            session,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approval item not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only a Workspace Admin can reverse a decision."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.put("/{idea_id}/review-edit", response_model=IdeaDetailRecord)
async def put_review_edit(
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    """An approver, or the submitter's HoD, corrects an idea that is in approval."""
    try:
        return await review_edit_idea(tenant.tenant_id, identity.user.id, idea_id, command, session)
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only approvers of this idea can edit it."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/approvals/{stage_id}", response_model=IdeaDetailRecord)
async def decide_approval(
    idea_id: uuid.UUID,
    stage_id: uuid.UUID,
    command: ApprovalDecisionCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaDetailRecord:
    try:
        return await decide_approval_stage(
            tenant.tenant_id,
            identity.user.id,
            idea_id,
            stage_id,
            command,
            settings,
            session,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approval item not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="This approval item is assigned to another person."
        ) from error
    except CommentsNeedReviewError as error:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "comments_need_review",
                "count": error.count,
                "message": f"{error.count} review comment(s) have no reply from you yet.",
            },
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{idea_id}/comments", response_model=CommentThread)
async def get_idea_comments(
    idea_id: uuid.UUID,
    identity: AuthenticatedIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> CommentThread:
    try:
        return await get_comment_thread(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, session
        )
    except CommentNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except CommentForbiddenError as error:
        raise HTTPException(
            status_code=403, detail="Review comments are open to the people involved."
        ) from error


@router.post("/{idea_id}/comments", response_model=CommentThread, status_code=201)
async def add_idea_comment(
    idea_id: uuid.UUID,
    command: CommentCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> CommentThread:
    try:
        return await post_comment(
            tenant.tenant_id, identity.user.id, identity.roles, idea_id, command, settings, session
        )
    except CommentNotFoundError as error:
        raise HTTPException(status_code=404, detail="Comment not found.") from error
    except CommentForbiddenError as error:
        raise HTTPException(
            status_code=403,
            detail="You can comment while the idea is in approval and you are involved in it.",
        ) from error


@router.put("/{idea_id}/charter", response_model=ProjectCharterRecord)
async def save_charter(
    idea_id: uuid.UUID,
    command: ProjectCharterCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    autosave: bool = False,
) -> ProjectCharterRecord:
    try:
        return await save_project_charter(
            tenant.tenant_id,
            identity.user.id,
            idea_id,
            command,
            settings,
            session,
            autosave=autosave,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only the idea owner can edit this charter."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/charter/submit", response_model=ProjectCharterRecord)
async def submit_charter(
    idea_id: uuid.UUID,
    command: ProjectCharterCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> ProjectCharterRecord:
    try:
        return await save_project_charter(
            tenant.tenant_id,
            identity.user.id,
            idea_id,
            command,
            settings,
            session,
            submit=True,
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Idea not found.") from error
    except IdeaAccessError as error:
        raise HTTPException(
            status_code=403, detail="Only the idea owner can submit this charter."
        ) from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("", response_model=IdeaRecord, status_code=status.HTTP_201_CREATED)
async def create_idea(
    command: IdeaUpsertCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaRecord:
    try:
        return await save_idea(tenant.tenant_id, identity.user.id, command, session)
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.put("/{idea_id}", response_model=IdeaRecord)
async def update_idea(
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaRecord:
    try:
        return await save_idea(tenant.tenant_id, identity.user.id, command, session, idea_id)
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Editable idea not found.") from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/submit", response_model=IdeaRecord)
async def submit_draft(
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaRecord:
    try:
        return await submit_idea(
            tenant.tenant_id, identity.user.id, idea_id, command, session, settings
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Draft idea not found.") from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/{idea_id}/resubmit", response_model=IdeaRecord)
async def resubmit_corrected_idea(
    idea_id: uuid.UUID,
    command: IdeaUpsertCommand,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> IdeaRecord:
    try:
        return await resubmit_idea(
            tenant.tenant_id, identity.user.id, idea_id, command, session, settings
        )
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Corrected idea not found.") from error
    except IdeaValidationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete("/{idea_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_draft(
    idea_id: uuid.UUID,
    identity: ContributorIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> None:
    try:
        await delete_draft_idea(tenant.tenant_id, identity.user.id, idea_id, session)
    except IdeaNotFoundError as error:
        raise HTTPException(status_code=404, detail="Draft idea not found.") from error


@admin_router.get("/charter-defaults", response_model=CharterDefaults)
async def read_charter_defaults(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> CharterDefaults:
    return await get_charter_defaults(tenant.tenant_id, session)


@admin_router.put("/charter-defaults", response_model=CharterDefaults)
async def write_charter_defaults(
    command: CharterDefaultsCommand,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> CharterDefaults:
    try:
        return await update_charter_defaults(tenant.tenant_id, command, session)
    except CharterDefaultsError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@admin_router.get("/idea-bank-policy", response_model=IdeaBankPolicySummary)
async def read_idea_bank_policy(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> IdeaBankPolicySummary:
    return await get_idea_bank_policy(tenant.tenant_id, session)


@admin_router.put("/idea-bank-policy", response_model=IdeaBankPolicySummary)
async def write_idea_bank_policy(
    command: IdeaBankPolicyCommand,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> IdeaBankPolicySummary:
    return await update_idea_bank_policy(tenant.tenant_id, command, session)
