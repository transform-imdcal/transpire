import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TenantOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class IdeaStatus(str, enum.Enum):
    DRAFT = "draft"
    SUBMITTED = "submitted"
    NEEDS_CORRECTION = "needs_correction"
    REJECTED = "rejected"
    APPROVED = "approved"
    CHARTER_IN_PROGRESS = "charter_in_progress"
    CHARTER_SUBMITTED = "charter_submitted"
    WITHDRAWN = "withdrawn"


class Idea(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "ideas"
    __table_args__ = (
        UniqueConstraint("tenant_id", "reference", name="uq_ideas_tenant_reference"),
        CheckConstraint("draft_step >= 1 AND draft_step <= 4", name="ck_ideas_draft_step_range"),
        Index("ix_ideas_tenant_status_submitted", "tenant_id", "status", "submitted_at"),
        Index("ix_ideas_tenant_submitter", "tenant_id", "submitter_user_id"),
    )

    reference: Mapped[str] = mapped_column(String(40), nullable=False)
    submitter_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[IdeaStatus] = mapped_column(
        Enum(
            IdeaStatus,
            name="idea_status",
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=IdeaStatus.DRAFT,
    )
    draft_step: Mapped[int] = mapped_column(nullable=False, default=1)
    idea_type: Mapped[str] = mapped_column(String(30), nullable=False, default="kaizen")
    project_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    project_subtype: Mapped[str | None] = mapped_column(String(80), nullable=True)
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    category_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    subcategory_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    process_area_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    title: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    problem_statement: Mapped[str] = mapped_column(Text, nullable=False, default="")
    business_case: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # What the before/after figures measure, e.g. "Tooling wait per changeover".
    measure_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    current_state: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    baseline_uom: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    target_state: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    target_uom: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    target_completion_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    impacts: Mapped[list[str]] = mapped_column(ARRAY(String(24)), nullable=False, default=list)
    estimated_annual_saving: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    cost_avoidance: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    investment_required: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    # Contributor's own words on how the idea fits the impact areas and the estimate.
    impact_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    financial_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # ISO 4217 code the contributor entered the estimate in.
    financial_currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    usd_exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8), nullable=True)
    fx_rate_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    workflow_version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workflow_versions.id", ondelete="RESTRICT"), nullable=True
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The workflow steps this idea goes through, chosen by the workflow's conditions when it
    # was submitted. Empty for ideas submitted before conditions: they follow every step.
    approval_route: Mapped[list[dict[str, object]] | None] = mapped_column(JSONB, nullable=True)


class IdeaBankPolicy(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "idea_bank_policies"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_idea_bank_policies_tenant"),)

    detail_level: Mapped[str] = mapped_column(String(24), nullable=False, default="operational")
    # No longer read: owner and team names are always shown so people can find and join improvements.
    # Kept until a later migration drops the column.
    show_contributor: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    show_financials: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class IdeaApprovalStage(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "idea_approval_stages"
    __table_args__ = (
        Index("ix_idea_approval_stages_idea_round_order", "idea_id", "round_number", "stage_order"),
        Index("ix_idea_approval_stages_tenant_assignee", "tenant_id", "assignee_user_id", "status"),
        Index("ix_idea_approval_stages_tenant_idea", "tenant_id", "idea_id"),
    )

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(nullable=False, default=1)
    stage_order: Mapped[int] = mapped_column(nullable=False)
    stage_key: Mapped[str] = mapped_column(String(80), nullable=False)
    stage_name: Mapped[str] = mapped_column(String(160), nullable=False)
    # One row is one approver's task. Rows sharing ``stage_order`` belong to the same
    # workflow step: ``completion`` says whether any one or all of them must approve, and
    # ``sequence`` orders approvers inside an "all in sequence" step (0 for everyone else).
    # Assignee columns are empty only for a step that was skipped during resolution.
    sequence: Mapped[int] = mapped_column(nullable=False, default=0)
    completion: Mapped[str] = mapped_column(String(8), nullable=False, default="all")
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    assignee_membership_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memberships.id", ondelete="RESTRICT"), nullable=True
    )
    assignee_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    assignee_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    assignee_email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    sla_hours: Mapped[int] = mapped_column(nullable=False, default=48)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting")
    # How the task arose: "route" (the workflow), "delegated" (handed over), "added" (an extra
    # approver brought in by the approver), "returned" (sent back for correction from the
    # level above) or "reopened" (a Workspace Admin reversed the decision). Only route tasks
    # are re-resolved when the HR directory or a group changes.
    origin: Mapped[str] = mapped_column(
        String(16), nullable=False, default="route", server_default="route"
    )
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    actioned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Email bookkeeping, so every notice is sent exactly once however often dispatch runs.
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closure_notified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Overdue reminders sent for this task, and when; the last one also escalates.
    reminder_count: Mapped[int] = mapped_column(nullable=False, default=0)
    last_reminded_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class IdeaStepConsultation(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """Who was asked for comments when a workflow step started. Also grants them the
    right to comment on the idea."""

    __tablename__ = "idea_step_consultations"
    __table_args__ = (
        UniqueConstraint(
            "idea_id", "round_number", "stage_order", name="uq_idea_step_consultations_step"
        ),
    )

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(nullable=False)
    stage_order: Mapped[int] = mapped_column(nullable=False)
    stage_name: Mapped[str] = mapped_column(String(160), nullable=False)
    user_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class IdeaComment(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """Review comments on an idea in approval: advice from consulted colleagues, and the
    approver's or submitter's replies."""

    __tablename__ = "idea_comments"
    __table_args__ = (Index("ix_idea_comments_tenant_idea", "tenant_id", "idea_id", "created_at"),)

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    round_number: Mapped[int] = mapped_column(nullable=False, default=1)
    author_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("idea_comments.id", ondelete="CASCADE"), nullable=True
    )
    body: Mapped[str] = mapped_column(Text, nullable=False)


class ProjectCharter(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "project_charters"
    __table_args__ = (
        UniqueConstraint("idea_id", name="uq_project_charters_idea"),
        Index("ix_project_charters_tenant_idea", "tenant_id", "idea_id"),
    )

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    sponsor: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    leader: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # People picked from the workspace. The name columns above keep a readable snapshot.
    sponsor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    leader_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_completion_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    team_members: Mapped[list[str]] = mapped_column(
        ARRAY(String(200)), nullable=False, default=list
    )
    team_membership_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, default=list
    )
    in_scope: Mapped[str] = mapped_column(Text, nullable=False, default="")
    out_of_scope: Mapped[str] = mapped_column(Text, nullable=False, default="")
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="")
    benefit_type: Mapped[str] = mapped_column(String(40), nullable=False, default="cost_saving")
    kpi_name: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    budget_approved: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    impact_areas: Mapped[list[str]] = mapped_column(ARRAY(String(24)), nullable=False, default=list)
    belt_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    action_items: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    # Milestones agreed in the charter. Submitting turns them into the project's baseline plan.
    milestone_plan: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    monthly_tracking: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list
    )
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class JoinRequestStatus(str, enum.Enum):
    PENDING = "pending"
    ACCEPTED = "accepted"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class IdeaJoinRequest(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """A colleague asking to help deliver an approved idea. The idea's owner accepts or declines."""

    __tablename__ = "idea_join_requests"
    __table_args__ = (
        Index("ix_idea_join_requests_tenant_idea_status", "tenant_id", "idea_id", "status"),
        Index(
            "uq_idea_join_requests_one_pending",
            "idea_id",
            "requester_user_id",
            unique=True,
            postgresql_where=text("status = 'pending'"),
        ),
    )

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    requester_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    membership_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memberships.id", ondelete="CASCADE"), nullable=False
    )
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=JoinRequestStatus.PENDING.value
    )
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IdeaEndorsement(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """A colleague asked by the idea's owner to back it. Support only: never part of approval."""

    __tablename__ = "idea_endorsements"
    __table_args__ = (
        UniqueConstraint("idea_id", "endorser_user_id", name="uq_idea_endorsements_endorser"),
        CheckConstraint(
            "status IN ('requested', 'endorsed', 'declined')", name="ck_idea_endorsements_status"
        ),
        Index("ix_idea_endorsements_tenant_idea", "tenant_id", "idea_id", "status"),
        Index("ix_idea_endorsements_tenant_endorser", "tenant_id", "endorser_user_id", "status"),
    )

    idea_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False
    )
    endorser_user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    requested_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="requested")
    message: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    comment: Mapped[str] = mapped_column(String(600), nullable=False, default="")
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class IdeaReferenceCounter(UUIDPrimaryKeyMixin, TenantOwnedMixin, Base):
    """The last serial handed out for one site code in one financial year (see ideas.reference).

    Serials are never reused, even when a draft is deleted, so a reference always means one idea.
    """

    __tablename__ = "idea_reference_counters"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "financial_year", "site_code", name="uq_idea_reference_counters_scope"
        ),
    )

    financial_year: Mapped[str] = mapped_column(String(4), nullable=False)
    site_code: Mapped[str] = mapped_column(String(8), nullable=False)
    last_serial: Mapped[int] = mapped_column(nullable=False, default=0)
