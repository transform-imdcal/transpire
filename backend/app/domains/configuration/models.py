import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.models import Base, TenantOwnedMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ConfigurationItem(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "configuration_items"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "kind", "code", name="uq_configuration_items_tenant_kind_code"
        ),
        Index("ix_configuration_items_tenant_kind_active", "tenant_id", "kind", "is_active"),
        Index(
            "uq_configuration_items_tenant_kind_short_code",
            "tenant_id",
            "kind",
            "short_code",
            unique=True,
            postgresql_where=text("short_code IS NOT NULL"),
        ),
    )

    kind: Mapped[str] = mapped_column(String(40), nullable=False)
    code: Mapped[str] = mapped_column(String(80), nullable=False)
    # Sites only: the short code in idea references, e.g. AHD in IDEA-FY2627-AHD-0001.
    short_code: Mapped[str | None] = mapped_column(String(6), nullable=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="RESTRICT"), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    applies_to_all_sites: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    guidance: Mapped[dict[str, object]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    # Sites only: the HR location texts that place people at this site. An entry with * or ?
    # is a pattern (``neou_*``), so new cost centres join without a new site appearing.
    hr_names: Mapped[list[str]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    # Sites only: the country the site is in. Department-head rules for a country apply to
    # every site in it. The HR file has no country, so admins set it once per site.
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)


class DepartmentSite(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "department_sites"
    __table_args__ = (
        UniqueConstraint("tenant_id", "department_id", "site_id", name="uq_department_sites_scope"),
        Index("ix_department_sites_tenant_department", "tenant_id", "department_id"),
        Index("ix_department_sites_tenant_site", "tenant_id", "site_id"),
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("configuration_items.id", ondelete="CASCADE"),
        nullable=False,
    )
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("configuration_items.id", ondelete="CASCADE"),
        nullable=False,
    )


class WorkflowVersionStatus(str, enum.Enum):
    DRAFT = "draft"
    PUBLISHED = "published"
    RETIRED = "retired"


class WorkflowDefinition(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "workflow_definitions"
    __table_args__ = (
        UniqueConstraint("tenant_id", "key", name="uq_workflow_definitions_tenant_key"),
    )

    key: Mapped[str] = mapped_column(String(80), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class WorkflowVersion(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "workflow_versions"
    __table_args__ = (
        UniqueConstraint("workflow_id", "version", name="uq_workflow_versions_workflow_version"),
        Index("ix_workflow_versions_tenant_status", "tenant_id", "status"),
    )

    workflow_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workflow_definitions.id", ondelete="CASCADE"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[WorkflowVersionStatus] = mapped_column(
        Enum(
            WorkflowVersionStatus,
            name="workflow_version_status",
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=WorkflowVersionStatus.DRAFT,
    )
    stages: Mapped[list[dict[str, object]]] = mapped_column(JSONB, nullable=False, default=list)
    # Optional order of the steps with Yes/No condition blocks (see ideas/route_flow.py).
    # Empty: every step runs, in ``stages`` order.
    flow: Mapped[list[dict[str, object]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default="[]"
    )
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ApproverGroup(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """A user group (shown as "User groups"). Approval groups are what fixed workflow
    steps route to (e.g. "Finance Head"); notification groups are only asked for comments.
    Editing a group re-routes future and pending work without a new workflow version."""

    __tablename__ = "approver_groups"
    __table_args__ = (UniqueConstraint("tenant_id", "name", name="uq_approver_groups_tenant_name"),)

    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    member_membership_ids: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    round_robin_cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # "approval": can approve fixed steps and be notified. "notification": comments only.
    purpose: Mapped[str] = mapped_column(String(16), nullable=False, default="approval")


class DepartmentHeadRule(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    """Who heads a department, at one level: a site, a country, or the whole group.

    The HR file's HoD column holds functional heads, not the head of the department, so
    admins keep these rules. A "Department head" approval step uses the most specific rule
    that covers the submitter: their site, then their site's country, then the group.
    """

    __tablename__ = "department_head_rules"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "department_id", "scope_key", name="uq_department_head_rules_scope"
        ),
        Index("ix_department_head_rules_tenant_department", "tenant_id", "department_id"),
    )

    department_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="CASCADE"), nullable=False
    )
    # "site", "country" or "group".
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    site_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("configuration_items.id", ondelete="CASCADE"), nullable=True
    )
    country: Mapped[str | None] = mapped_column(String(80), nullable=True)
    # "site:<id>", "country:<lower-case name>" or "group": one rule per department and place.
    scope_key: Mapped[str] = mapped_column(String(120), nullable=False)
    # The head. Cleared (rule vacant) when their membership is removed.
    membership_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("memberships.id", ondelete="SET NULL"), nullable=True
    )
    # Set by the HR sync when the head left, moved department or moved out of the rule's
    # place; cleared when an admin confirms or changes the rule.
    attention: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    attention_note: Mapped[str] = mapped_column(String(400), nullable=False, default="")
    # The attention an admin confirmed as intended (e.g. the head sits in Group IT but heads
    # IT in India): the sync does not raise that same one again.
    acknowledged: Mapped[str] = mapped_column(String(24), nullable=False, default="")
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
