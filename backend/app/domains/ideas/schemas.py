import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

# Ceiling for any single money figure (₹10,000 crore, or $100 bn when entered in USD).
# Keeps absurd values off the leaderboard and well inside the Numeric(16, 2) columns.
MAX_AMOUNT = Decimal(100_000_000_000)

IdeaType = Literal["kaizen", "project"]
ImpactType = Literal["safety", "quality", "delivery", "cost", "productivity"]
DetailLevel = Literal["headline", "operational", "full"]
ApprovalDecision = Literal["approve", "needs_correction", "reject"]
BenefitType = Literal["cost_saving", "cost_avoidance", "both", "revenue", "kpi_only"]
ActionStatus = Literal["pending", "in_progress", "complete"]
TrackingStatus = Literal["", "on_track", "delayed", "achieved"]
Currency = Literal["INR", "USD", "EUR", "GBP", "AED", "SGD", "JPY", "CNY"]


class IdeaUpsertCommand(BaseModel):
    draft_step: int = Field(default=1, ge=1, le=4)
    idea_type: IdeaType = "kaizen"
    project_category: str | None = Field(default=None, max_length=80)
    project_subtype: str | None = Field(default=None, max_length=80)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    process_area_id: uuid.UUID | None = None
    title: str = Field(default="", max_length=120)
    problem_statement: str = Field(default="", max_length=600)
    business_case: str = Field(default="", max_length=600)
    measure_name: str = Field(default="", max_length=160)
    current_state: str = Field(default="", max_length=500)
    baseline_uom: str = Field(default="", max_length=40)
    target_state: str = Field(default="", max_length=500)
    target_uom: str = Field(default="", max_length=40)
    target_completion_date: date | None = None
    impacts: list[ImpactType] = Field(default_factory=list, max_length=5)
    estimated_annual_saving: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    cost_avoidance: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    investment_required: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    financial_currency: Currency = "INR"
    impact_comment: str = Field(default="", max_length=500)
    financial_comment: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def project_fields_match_type(self) -> "IdeaUpsertCommand":
        if self.idea_type == "kaizen":
            self.project_category = None
            self.project_subtype = None
        return self


class IdeaRecord(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    idea_type: str
    title: str
    category_id: uuid.UUID | None
    subcategory_id: uuid.UUID | None
    process_area_id: uuid.UUID | None
    impacts: list[str]
    updated_at: datetime
    submitted_at: datetime | None
    draft_step: int


class EditableIdeaRecord(IdeaUpsertCommand):
    id: uuid.UUID
    reference: str
    # "submitted" only for an approver's (or the submitter's HoD's) review edit.
    status: Literal["draft", "needs_correction", "submitted"]
    edit_mode: Literal["owner", "reviewer"] = "owner"
    updated_at: datetime
    correction_reason: str | None = None


class IdeaBankEntry(BaseModel):
    id: uuid.UUID
    reference: str
    title: str
    # Review status stays private: the Idea Bank is public and shows the idea, not its review.
    status: str | None = None
    idea_type: str
    category: str | None
    submitted_at: datetime | None
    contributor: str | None = None
    team: list[str] = Field(default_factory=list)
    subcategory: str | None = None
    process_area: str | None = None
    impacts: list[str] | None = None
    measure_name: str | None = None
    current_state: str | None = None
    baseline_uom: str | None = None
    target_state: str | None = None
    target_uom: str | None = None
    problem_statement: str | None = None
    business_case: str | None = None
    estimated_annual_saving: Decimal | None = None
    cost_avoidance: Decimal | None = None
    investment_required: Decimal | None = None
    impact_comment: str | None = None
    financial_comment: str | None = None
    financial_currency: str = "INR"
    estimated_annual_saving_usd: Decimal | None = None
    cost_avoidance_usd: Decimal | None = None
    investment_required_usd: Decimal | None = None
    usd_exchange_rate: Decimal | None = None
    fx_rate_date: date | None = None


# What the viewer can do about joining this idea's team:
# owner / member: already on it; pending: asked and waiting; available: may ask now;
# closed: not approved yet (or finished); not_allowed: Viewers cannot join teams.
JoinState = Literal["owner", "member", "pending", "available", "closed", "not_allowed"]


class JoinRequestCommand(BaseModel):
    message: str = Field(default="", max_length=500)


class JoinRequestRecord(BaseModel):
    id: uuid.UUID
    idea_id: uuid.UUID
    idea_reference: str
    idea_title: str
    requester_name: str
    requester_email: str
    requester_user_id: uuid.UUID | None = None
    message: str
    status: str
    created_at: datetime


class IdeaJourneyStage(BaseModel):
    stage_name: str
    status: str
    round_number: int
    stage_order: int
    # Steps with the same level run at the same time (parallel steps).
    level: int | None = None


class TeamPerson(BaseModel):
    """Someone on an idea's team, with enough to draw their avatar.

    ``photo_version`` changes whenever they update their photo, so it doubles as a cache key;
    it's null when they have no photo (or for a name typed into an older charter, with no user).
    """

    user_id: uuid.UUID | None = None
    name: str
    role: str  # owner | member
    photo_version: int | None = None


class IdeaReclassifyCommand(BaseModel):
    """An admin's correction of how an idea is classified. Content is never touched."""

    idea_type: IdeaType
    project_category: str | None = Field(default=None, max_length=80)
    project_subtype: str | None = Field(default=None, max_length=80)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason_has_words(cls, value: str) -> str:
        if len(value.strip()) < 3:
            raise ValueError("Say briefly why the idea is being reclassified.")
        return value.strip()


class ReclassifyState(BaseModel):
    """The idea's current classification, for the Reclassify dialog (Workspace Admins only)."""

    idea_type: str
    project_category: str | None = None
    project_subtype: str | None = None
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None
    subcategory_id: uuid.UUID | None = None


class IdeaSummaryRecord(IdeaBankEntry):
    """Read-only view of one idea for anyone who can see it in the Idea Bank.

    Fields hidden by the Idea Bank visibility policy are null; the ``shows_*`` flags tell the
    page whether a null means "hidden by policy" or "not provided". Owners, approvers, and
    Workspace Admins see every field.
    """

    # The review outcome, for the idea's managers only (owner, approvers, Workspace Admins).
    decision: Literal["approved", "rejected"] | None = None
    decided_at: datetime | None = None
    decided_by: str | None = None
    # The approval stage that made the final decision, printed around the seal.
    decided_stage: str | None = None
    # The submitter's user id, for linking their name; null when the contributor is hidden.
    submitter_user_id: uuid.UUID | None = None
    # "success" once the project closes as a success: the page shows a COMPLETED ribbon.
    project_status: str | None = None

    site: str | None = None
    department: str | None = None
    approval_journey: list[IdeaJourneyStage] = Field(default_factory=list)
    charter_available: bool = False
    charter_submitted: bool = False
    can_manage: bool = False
    # Supporting documents, view-only: whoever can open the idea (never a draft).
    can_view_documents: bool = False
    project_id: uuid.UUID | None = None
    join_state: JoinState = "closed"
    join_requests: list["JoinRequestRecord"] = Field(default_factory=list)
    people: list[TeamPerson] = Field(default_factory=list)
    shows_operational: bool = False
    shows_narrative: bool = False
    shows_contributor: bool = False
    shows_financials: bool = False
    # Set for Workspace Admins on a submitted idea: they may correct its classification.
    reclassify: ReclassifyState | None = None


class ExchangeRateRecord(BaseModel):
    base_currency: Literal["INR"] = "INR"
    quote_currency: Literal["USD"] = "USD"
    rate: Decimal
    rate_date: date
    source: str = "Frankfurter"


class IdeaBankPolicyCommand(BaseModel):
    # Owner and team names are always shown; the policy only limits detail and financials.
    detail_level: DetailLevel
    show_financials: bool


class IdeaBankPolicySummary(IdeaBankPolicyCommand):
    pass


class CatalogItem(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    parent_id: uuid.UUID | None
    site_ids: list[uuid.UUID] = Field(default_factory=list)
    applies_to_all_sites: bool = False
    guidance: dict[str, object] = Field(default_factory=dict)


class ApprovalStagePreview(BaseModel):
    key: str
    name: str
    approver_role: str
    assignee_name: str | None = None
    assignee_email: str | None = None
    assignee_status: Literal["active", "pending"] | None = None
    sla_hours: int
    required: bool
    parallel_with_previous: bool = False


class ApprovalContractPreview(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    version: int
    stages: list[ApprovalStagePreview]
    # Condition blocks that choose which stages an idea goes through (see route_flow.py).
    flow: list[dict[str, object]] = Field(default_factory=list)


class IdeaSubmissionCatalog(BaseModel):
    sites: list[CatalogItem]
    departments: list[CatalogItem]
    categories: list[CatalogItem]
    subcategories: list[CatalogItem]
    process_areas: list[CatalogItem]
    capex_subtypes: list[CatalogItem] = []
    approval_contract: ApprovalContractPreview | None = None
    # The person's own site and department, to start a new idea with.
    default_site_id: uuid.UUID | None = None
    default_department_id: uuid.UUID | None = None


class ApprovalStageRecord(BaseModel):
    id: uuid.UUID
    round_number: int
    stage_order: int
    level: int | None = None
    stage_key: str
    stage_name: str
    assignee_name: str | None
    assignee_email: str | None
    assignee_user_id: uuid.UUID | None = None
    sequence: int = 0
    completion: str = "all"
    resolution_note: str | None = None
    sla_hours: int
    status: str
    decision_comment: str | None
    due_at: datetime | None
    actioned_at: datetime | None
    is_actionable: bool = False
    # route, delegated, added (extra approver), returned (correction) or reopened (reversal).
    origin: str = "route"
    # A Workspace Admin may reverse this decision.
    is_reversible: bool = False


class CharterMilestone(BaseModel):
    """One milestone agreed in the charter. Tasks and progress are added in delivery."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4)
    title: str = Field(default="", max_length=200)
    # Several people can own a milestone. owner_user_id/owner_name are the older single owner,
    # still read from drafts saved before owners became a list.
    owner_user_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)
    owner_user_id: uuid.UUID | None = None
    owner_name: str = Field(default="", max_length=200)
    due_date: date | None = None
    weight: Decimal = Field(default=Decimal(0), ge=0, le=100)

    @model_validator(mode="after")
    def owners_include_the_older_single_owner(self) -> "CharterMilestone":
        if not self.owner_user_ids and self.owner_user_id:
            self.owner_user_ids = [self.owner_user_id]
        self.owner_user_ids = list(dict.fromkeys(self.owner_user_ids))
        self.owner_user_id = self.owner_user_ids[0] if self.owner_user_ids else None
        return self

    # No longer used: benefit tracking opens when every milestone is complete. Kept so drafts saved
    # before the change still load.
    benefits_start: bool = False


class CharterActionItem(BaseModel):
    action: str = Field(default="", max_length=500)
    plan_start: date | None = None
    plan_end: date | None = None
    actual_start: date | None = None
    actual_end: date | None = None
    owner: str = Field(default="", max_length=200)
    status: ActionStatus = "pending"
    phase: int | None = Field(default=None, ge=0, le=4)


class CharterMonthlyEntry(BaseModel):
    month: str = Field(min_length=3, max_length=3)
    ftm_plan: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    ftm_actual: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    line_of_sight: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    kpi_actual: Decimal | None = None
    status: TrackingStatus = ""


class CharterMonthlyRecord(CharterMonthlyEntry):
    finance_approved: bool = False


class ProjectCharterCommand(BaseModel):
    sponsor: str = Field(default="", max_length=200)
    leader: str = Field(default="", max_length=200)
    sponsor_user_id: uuid.UUID | None = None
    leader_user_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    site_id: uuid.UUID | None = None
    start_date: date | None = None
    target_completion_date: date | None = None
    team_members: list[str] = Field(default_factory=list, max_length=50)
    team_membership_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    in_scope: str = Field(default="", max_length=2000)
    out_of_scope: str = Field(default="", max_length=2000)
    objective: str = Field(default="", max_length=1200)
    benefit_type: BenefitType = "cost_saving"
    kpi_name: str = Field(default="", max_length=160)
    budget_approved: Decimal | None = Field(default=None, ge=0, le=MAX_AMOUNT)
    impact_areas: list[ImpactType] = Field(default_factory=list, max_length=5)
    belt_level: str | None = Field(default=None, max_length=40)
    action_items: list[CharterActionItem] = Field(default_factory=list, max_length=200)
    milestone_plan: list[CharterMilestone] = Field(default_factory=list, max_length=30)
    monthly_tracking: list[CharterMonthlyEntry] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def dates_are_ordered(self) -> "ProjectCharterCommand":
        if (
            self.start_date
            and self.target_completion_date
            and self.target_completion_date <= self.start_date
        ):
            raise ValueError("Target completion must be after the start date.")
        self.team_members = [name.strip() for name in self.team_members if name.strip()]
        return self


class ProjectCharterRecord(ProjectCharterCommand):
    monthly_tracking: list[CharterMonthlyRecord] = Field(default_factory=list, max_length=12)
    id: uuid.UUID
    status: Literal["draft", "submitted"]
    updated_at: datetime
    submitted_at: datetime | None
    team_invitations_queued: int = 0
    team_invitations_skipped: int = 0


class CharterIdeaContext(BaseModel):
    """What the approved idea already says, shown on the charter as "From the approved idea"."""

    id: uuid.UUID
    reference: str
    title: str
    idea_type: str
    project_subtype: str | None
    submitter_name: str
    submitter_user_id: uuid.UUID
    site_id: uuid.UUID | None
    site: str | None
    department_id: uuid.UUID | None
    department: str | None
    category: str | None
    subcategory: str | None
    impacts: list[str]
    measure_name: str = ""
    current_state: str
    baseline_uom: str
    target_state: str
    target_uom: str
    target_completion_date: date | None
    estimated_annual_saving: Decimal | None
    cost_avoidance: Decimal | None
    investment_required: Decimal | None
    financial_currency: str = "INR"
    kpi_hint: str
    suggested_benefit_type: str


class CharterWorkspaceRecord(BaseModel):
    project_id: uuid.UUID
    project_reference: str
    project_status: str
    can_edit: bool
    charter: ProjectCharterRecord
    idea: CharterIdeaContext


class IdeaDetailRecord(BaseModel):
    id: uuid.UUID
    reference: str
    status: str
    idea_type: str
    project_category: str | None
    project_subtype: str | None
    title: str
    submitter_name: str
    submitter_email: str
    submitter_user_id: uuid.UUID | None = None
    submitted_at: datetime | None
    updated_at: datetime
    site_id: uuid.UUID | None
    site: str | None
    department_id: uuid.UUID | None
    department: str | None
    category: str | None
    subcategory: str | None
    process_area: str | None
    problem_statement: str
    business_case: str
    measure_name: str = ""
    current_state: str
    baseline_uom: str
    target_state: str
    target_uom: str
    impacts: list[str]
    estimated_annual_saving: Decimal | None
    cost_avoidance: Decimal | None
    investment_required: Decimal | None
    financial_currency: str = "INR"
    impact_comment: str = ""
    financial_comment: str = ""
    estimated_annual_saving_usd: Decimal | None
    cost_avoidance_usd: Decimal | None
    investment_required_usd: Decimal | None
    usd_exchange_rate: Decimal | None
    fx_rate_date: date | None
    approval_stages: list[ApprovalStageRecord]
    charter_available: bool
    charter: ProjectCharterRecord | None
    can_edit_charter: bool
    project_id: uuid.UUID | None = None
    can_edit_idea: bool
    # An approver on the route, or the submitter's HoD, may correct the idea in approval.
    can_review_edit: bool = False
    correction_reason: str | None


class DelegateApprovalCommand(BaseModel):
    """Hand a pending approval to someone else, e.g. when it needs a more senior decision."""

    membership_id: uuid.UUID
    reason: str = Field(max_length=1000)

    @field_validator("reason")
    @classmethod
    def reason_is_meaningful(cls, value: str) -> str:
        if len(value.strip()) < 10:
            raise ValueError("Explain why you are delegating (at least 10 characters).")
        return value.strip()


class DelegateCandidate(BaseModel):
    membership_id: uuid.UUID
    display_name: str
    email: str
    status: Literal["active", "pending"]


class ApprovalDecisionCommand(BaseModel):
    decision: ApprovalDecision
    comment: str = Field(default="", max_length=1000)
    # Set after the approver has seen review comments they have not replied to.
    acknowledge_comments: bool = False

    @model_validator(mode="after")
    def reason_is_present(self) -> "ApprovalDecisionCommand":
        if self.decision != "approve" and not self.comment.strip():
            raise ValueError("Add a reason before returning or rejecting the idea.")
        return self


class HomeIdeaSummary(BaseModel):
    id: uuid.UUID
    reference: str
    title: str
    idea_type: str
    status: str
    submitted_at: datetime | None
    updated_at: datetime
    current_stage: str | None
    charter_available: bool
    charter_status: str | None
    can_edit_idea: bool
    can_delete_draft: bool
    correction_reason: str | None
    # Set once the idea is approved and its project exists (charter or delivery).
    project_id: uuid.UUID | None = None


class ApprovalWorkItem(BaseModel):
    idea_id: uuid.UUID
    reference: str
    title: str
    idea_type: str
    stage_id: uuid.UUID
    stage_name: str
    submitted_by: str
    submitted_by_user_id: uuid.UUID | None = None
    submitted_at: datetime | None
    due_at: datetime | None


class HomeWorkspaceSummary(BaseModel):
    ideas: list[HomeIdeaSummary]
    approval_items: list[ApprovalWorkItem]
    join_requests: list[JoinRequestRecord] = Field(default_factory=list)
    # Endorsements colleagues have asked this person for (see ideas/endorsements.py).
    endorsement_requests: list[dict[str, object]] = Field(default_factory=list)
