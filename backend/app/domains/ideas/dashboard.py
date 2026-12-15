"""Organisation dashboard for Home, following the URS Home dashboard.

Shares the leaderboard's period and "approved"/"implemented" meanings, but counts more ideas:
* the period is the current Indian financial year (April to March), counted by submission date;
* idea counts include every submitted idea, rejected and withdrawn too (drafts are never counted);
* "approved" and "implemented" (project closed as a success) mean the same thing;
* value is Finance-validated benefit only (never the submitted estimate), in ₹ lakhs; and
  the Idea Bank's "show financial estimates" policy hides money from people who aren't
  Workspace Admins.
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.models import ConfigurationItem
from app.domains.ideas.leaderboard import (
    APPROVED_STATUSES,
    _period,
    financial_year_of,
)
from app.domains.ideas.models import Idea, IdeaBankPolicy, IdeaStatus
from app.domains.ideas.org_fallback import effective_site_id
from app.domains.identity.access import is_workspace_admin
from app.domains.identity.models import Membership, MembershipStatus
from app.domains.identity.queries import contributing_membership
from app.domains.projects.controllers import LAKH, benefit_totals
from app.domains.projects.models import Project, ProjectBenefitMonth, ProjectStatus

TOP_CATEGORIES = 6
STATUS_BUCKETS = (
    ("review", "In approval"),
    ("correction", "Needs correction"),
    ("approved", "Approved"),
    ("delivery", "In delivery"),
    ("implemented", "Implemented"),
    ("closed", "Rejected or withdrawn"),
)
IMPACTS = (
    ("safety", "Safety"),
    ("quality", "Quality"),
    ("delivery", "Delivery"),
    ("cost", "Cost"),
    ("productivity", "People Productivity"),
)


def _status_bucket(status: IdeaStatus, project_status: str | None) -> str:
    if project_status == ProjectStatus.SUCCESS.value:
        return "implemented"
    if status == IdeaStatus.CHARTER_SUBMITTED:
        return "delivery"
    if status in {IdeaStatus.APPROVED, IdeaStatus.CHARTER_IN_PROGRESS}:
        return "approved"
    if status == IdeaStatus.NEEDS_CORRECTION:
        return "correction"
    if status in {IdeaStatus.REJECTED, IdeaStatus.WITHDRAWN}:
        return "closed"
    return "review"


class DashboardKpi(BaseModel):
    key: str
    label: str
    value: Decimal | int
    unit: str  # count | lakhs
    this_month: Decimal | int | None = None
    last_month: Decimal | int | None = None


class DashboardCount(BaseModel):
    key: str
    label: str
    count: int


class DashboardMonth(BaseModel):
    month: str  # YYYY-MM
    plan: Decimal
    actual: Decimal


class DashboardSite(BaseModel):
    id: uuid.UUID
    name: str


class Dashboard(BaseModel):
    financial_year: int
    # What the filters can choose from, and what's chosen. month is YYYY-MM within the year.
    financial_years: list[int] = []
    sites: list[DashboardSite] = []
    site_id: uuid.UUID | None = None
    month: str | None = None
    months: list[str] = []
    period_label: str
    shows_money: bool
    kpis: list[DashboardKpi]
    ideas_per_person: Decimal
    pending: int
    kaizens: int
    projects: int
    participation_percent: Decimal
    cost_avoidance: Decimal | None
    funnel: list[DashboardCount]
    categories: list[DashboardCount]
    # Where this year's ideas are now (each idea once) and what they improve (an idea may tick several).
    statuses: list[DashboardCount] = []
    impacts: list[DashboardCount] = []
    savings_months: list[DashboardMonth]


def _month_key(moment: datetime | date) -> str:
    return f"{moment.year:04d}-{moment.month:02d}"


def _previous_month(today: date) -> date:
    return date(today.year - 1, 12, 1) if today.month == 1 else date(today.year, today.month - 1, 1)


class DashboardFilterError(ValueError):
    """A filter value that doesn't fit; the message is safe to show."""


async def get_dashboard(
    tenant_id: uuid.UUID,
    roles: list[str],
    session: AsyncSession,
    *,
    financial_year: int | None = None,
    site_id: uuid.UUID | None = None,
    month: str | None = None,
) -> Dashboard:
    today = datetime.now(UTC).date()
    year = financial_year or financial_year_of(today)
    start, end, label = _period(year, "all")
    fy_months = [
        _month_key(date(year + (index + 3) // 12, (index + 3) % 12 + 1, 1)) for index in range(12)
    ]
    if month and month not in fy_months:
        raise DashboardFilterError("Choose a month within the financial year.")
    # Trends compare the chosen month (or this month, or the year's last month) with the one before.
    reference = (
        date(int(month[:4]), int(month[5:]), 1)
        if month
        else today
        if _month_key(today) in fy_months
        else date(year + 1, 3, 1)
    )
    this_month, last_month = _month_key(reference), _month_key(_previous_month(reference))
    if month:
        start = datetime(reference.year, reference.month, 1, tzinfo=UTC)
        following = date(reference.year + reference.month // 12, reference.month % 12 + 1, 1)
        end = datetime(following.year, following.month, 1, tzinfo=UTC)
        label = f"{reference:%b %Y}"
    category = aliased(ConfigurationItem)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        policy = await session.scalar(
            select(IdeaBankPolicy).where(IdeaBankPolicy.tenant_id == tenant_id)
        )
        shows_money = is_workspace_admin(roles) or bool(policy and policy.show_financials)

        rows = (
            await session.execute(
                select(Idea, category.name, Project.id, Project.status)
                .outerjoin(category, category.id == Idea.category_id)
                .outerjoin(Project, Project.idea_id == Idea.id)
                .where(
                    Idea.tenant_id == tenant_id,
                    # Every submitted idea counts, rejected and withdrawn included; drafts don't.
                    Idea.status != IdeaStatus.DRAFT,
                    Idea.submitted_at >= start,
                    Idea.submitted_at < end,
                    *([effective_site_id() == site_id] if site_id else []),
                )
            )
        ).all()
        project_ids = [row[2] for row in rows if row[2] is not None]
        months_by_project: dict[uuid.UUID, list[ProjectBenefitMonth]] = {}
        if project_ids:
            for benefit in (
                await session.scalars(
                    select(ProjectBenefitMonth).where(
                        ProjectBenefitMonth.tenant_id == tenant_id,
                        ProjectBenefitMonth.project_id.in_(project_ids),
                    )
                )
            ).all():
                months_by_project.setdefault(benefit.project_id, []).append(benefit)

        members = await session.scalar(
            select(func.count(Membership.id)).where(
                Membership.tenant_id == tenant_id,
                Membership.status == MembershipStatus.ACTIVE,
                contributing_membership(Membership.id, tenant_id),
                *([Membership.site_id == site_id] if site_id else []),
            )
        )
        pending = await session.scalar(
            select(func.count(Idea.id)).where(
                Idea.tenant_id == tenant_id,
                Idea.status == IdeaStatus.SUBMITTED,
                *([effective_site_id() == site_id] if site_id else []),
            )
        )
        site_rows = (
            await session.execute(
                select(ConfigurationItem.id, ConfigurationItem.name)
                .where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.kind == "site",
                    ConfigurationItem.is_active.is_(True),
                )
                .order_by(ConfigurationItem.sort_order, ConfigurationItem.name)
            )
        ).all()
        first = await session.scalar(
            select(func.min(Idea.submitted_at)).where(
                Idea.tenant_id == tenant_id, Idea.submitted_at.is_not(None)
            )
        )

    submitted_by_month: Counter[str] = Counter()
    contributors: set[uuid.UUID] = set()
    contributors_by_month: dict[str, set[uuid.UUID]] = {}
    categories: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    impacts: Counter[str] = Counter()
    kaizens = projects = approved = in_delivery = implemented = 0
    value = cost_avoidance = Decimal(0)
    plan_by_month: dict[str, Decimal] = {}
    actual_by_month: dict[str, Decimal] = {}
    validated_by_month: Counter[str] = Counter()
    for idea, category_name, project_id, project_status in rows:
        key = _month_key(idea.submitted_at)
        submitted_by_month[key] += 1
        contributors.add(idea.submitter_user_id)
        contributors_by_month.setdefault(key, set()).add(idea.submitter_user_id)
        categories[category_name or "Unclassified"] += 1
        kaizens += idea.idea_type == "kaizen"
        statuses[_status_bucket(idea.status, project_status)] += 1
        impacts.update(set(idea.impacts or []))
        projects += idea.idea_type == "project"
        if idea.status in APPROVED_STATUSES:
            approved += 1
            cost_avoidance += Decimal(idea.cost_avoidance or 0) / LAKH
        if project_status and project_status != ProjectStatus.CHARTER_IN_PROGRESS.value:
            in_delivery += 1
        implemented += project_status == ProjectStatus.SUCCESS.value
        months = months_by_project.get(project_id, []) if project_id else []
        _, validated, _ = benefit_totals(months)
        value += Decimal(validated)
        for benefit in months:
            month_key = _month_key(benefit.month)
            plan_by_month[month_key] = plan_by_month.get(month_key, Decimal(0)) + benefit.plan
            actual_by_month[month_key] = actual_by_month.get(month_key, Decimal(0)) + (
                benefit.actual or Decimal(0)
            )
            if benefit.finance_status == "validated":
                validated_by_month[month_key] += benefit.actual or Decimal(0)

    submitted = len(rows)
    current_year = financial_year_of(today)
    first_year = financial_year_of(first.date()) if first else current_year
    top = categories.most_common(TOP_CATEGORIES)
    other = submitted - sum(count for _, count in top)
    two = Decimal("0.01")
    kpis = [
        DashboardKpi(
            key="submitted",
            label="Ideas submitted",
            value=submitted,
            unit="count",
            this_month=submitted_by_month[this_month],
            last_month=submitted_by_month[last_month],
        ),
        DashboardKpi(key="implemented", label="Ideas implemented", value=implemented, unit="count"),
        DashboardKpi(
            key="contributors",
            label="Active contributors",
            value=len(contributors),
            unit="count",
            this_month=len(contributors_by_month.get(this_month, set())),
            last_month=len(contributors_by_month.get(last_month, set())),
        ),
    ]
    if shows_money:
        kpis.append(
            DashboardKpi(
                key="value",
                label="Value generated",
                value=value.quantize(two),
                unit="lakhs",
                this_month=Decimal(validated_by_month[this_month]).quantize(two),
                last_month=Decimal(validated_by_month[last_month]).quantize(two),
            )
        )
    return Dashboard(
        financial_year=year,
        financial_years=list(range(current_year, min(first_year, year) - 1, -1)),
        sites=[DashboardSite(id=row[0], name=row[1]) for row in site_rows],
        site_id=site_id,
        month=month,
        months=fy_months,
        period_label=label,
        shows_money=shows_money,
        kpis=kpis,
        ideas_per_person=(Decimal(submitted) / Decimal(members or 1)).quantize(two),
        pending=int(pending or 0),
        kaizens=kaizens,
        projects=projects,
        participation_percent=(Decimal(len(contributors) * 100) / Decimal(members or 1)).quantize(
            Decimal("0.1")
        ),
        cost_avoidance=cost_avoidance.quantize(two) if shows_money else None,
        funnel=[
            DashboardCount(key="submitted", label="Submitted", count=submitted),
            DashboardCount(key="approved", label="Approved", count=approved),
            DashboardCount(key="delivery", label="In delivery", count=in_delivery),
            DashboardCount(key="implemented", label="Implemented", count=implemented),
        ],
        categories=[DashboardCount(key=name, label=name, count=count) for name, count in top]
        + ([DashboardCount(key="other", label="Other", count=other)] if other > 0 else []),
        statuses=[
            DashboardCount(key=key, label=label, count=statuses[key])
            for key, label in STATUS_BUCKETS
            if statuses[key]
        ],
        impacts=[
            DashboardCount(key=key, label=label, count=impacts[key]) for key, label in IMPACTS
        ],
        savings_months=[
            DashboardMonth(
                month=key,
                plan=plan_by_month.get(key, Decimal(0)).quantize(two),
                actual=actual_by_month.get(key, Decimal(0)).quantize(two),
            )
            for key in fy_months
        ]
        if shows_money
        else [],
    )
