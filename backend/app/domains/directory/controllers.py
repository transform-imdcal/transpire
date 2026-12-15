import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.directory.models import DirectoryEmployee, DirectoryRun, DirectorySource
from app.domains.directory.schemas import (
    DirectoryEmployeeSummary,
    DirectoryOverview,
    DirectoryRunSummary,
    DirectorySourceView,
    UnresolvedReference,
    VerifyEmployeesResult,
    VerifyOutcome,
)
from app.domains.directory.sync import (
    PRIMARY_SLUG,
    _domain_allowed,
    get_source,
    inbox_folder,
    unresolved_references,
    waiting_files,
)
from app.domains.identity.models import Membership, MembershipStatus, User
from app.domains.identity.schemas import SessionIdentity
from app.domains.tenants.models import Tenant
from app.domains.tenants.repositories import SQLAlchemyTenantRepository

tenant_repository = SQLAlchemyTenantRepository()
REVIEW_STATES = ("pending", "approved", "excluded")


ORGANISATION_COLOURS = 6  # matches the palette in organisation-tag.module.css


def source_view(
    source: DirectorySource,
    settings: Settings,
    tenant_slug: str,
    counts: dict[str, int] | None = None,
    last_applied_at: datetime | None = None,
    last_run_status: str | None = None,
    colour: int = 0,
) -> DirectorySourceView:
    folder = inbox_folder(settings, tenant_slug, source.slug)
    depth = 1 if source.slug == PRIMARY_SLUG else 2  # show from the inbox root's own name
    counts = counts or {}
    return DirectorySourceView(
        id=source.id,
        name=source.name,
        slug=source.slug,
        is_primary=source.is_primary,
        allowed_email_domains=list(source.allowed_email_domains or []),
        max_drop_percent=source.max_drop_percent,
        retention_days=source.retention_days,
        file_name_pattern=source.file_name_pattern or "",
        file_name_match=source.file_name_match or "pattern",
        column_mapping=source.column_mapping,
        sftp_enabled=source.enabled,
        sftp_host=source.host,
        inbox_folder="/".join(
            part.name for part in (*reversed(folder.parents[:depth]), folder) if part.name
        ),
        inbox_waiting=[path.name for path in waiting_files(folder)],
        employees_active=int(counts.get("active", 0)),
        employees_missing=int(counts.get("missing", 0)),
        employees_left=int(counts.get("left", 0)),
        last_applied_at=last_applied_at,
        last_run_status=last_run_status,
        colour=colour,
    )


async def get_overview(
    tenant_id: uuid.UUID, tenant_slug: str, settings: Settings, session: AsyncSession
) -> DirectoryOverview:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await get_source(session, tenant_id, None)  # every workspace has a primary source
        sources = (
            await session.scalars(
                select(DirectorySource)
                .where(DirectorySource.tenant_id == tenant_id)
                .order_by(DirectorySource.is_primary.desc(), DirectorySource.name)
            )
        ).all()
        colours = {
            source.id: position % ORGANISATION_COLOURS
            for position, source in enumerate(
                sorted(sources, key=lambda item: (item.created_at, str(item.id)))
            )
        }
        counts: dict[uuid.UUID, dict[str, int]] = {}
        for source_id, status, count in (
            await session.execute(
                select(DirectoryEmployee.source_id, DirectoryEmployee.status, func.count())
                .where(DirectoryEmployee.tenant_id == tenant_id)
                .group_by(DirectoryEmployee.source_id, DirectoryEmployee.status)
            )
        ).all():
            counts.setdefault(source_id, {})[status] = int(count)
        applied = dict(
            (
                await session.execute(
                    select(DirectoryRun.source_id, func.max(DirectoryRun.created_at))
                    .where(DirectoryRun.tenant_id == tenant_id, DirectoryRun.status == "applied")
                    .group_by(DirectoryRun.source_id)
                )
            ).all()
        )
        latest = (
            select(
                DirectoryRun.source_id,
                DirectoryRun.status,
                func.row_number()
                .over(partition_by=DirectoryRun.source_id, order_by=DirectoryRun.created_at.desc())
                .label("position"),
            )
            .where(DirectoryRun.tenant_id == tenant_id, DirectoryRun.status != "previewed")
            .subquery()
        )
        last_status = dict(
            (
                await session.execute(
                    select(latest.c.source_id, latest.c.status).where(latest.c.position == 1)
                )
            ).all()
        )
        with_account = await session.scalar(
            select(func.count()).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.status != "left",
                DirectoryEmployee.user_id.is_not(None),
            )
        )
        awaiting = await session.scalar(
            select(func.count()).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.status == "active",
                DirectoryEmployee.access_review == "pending",
            )
        )
        records = list(
            (
                await session.scalars(
                    select(DirectoryEmployee).where(DirectoryEmployee.tenant_id == tenant_id)
                )
            ).all()
        )
        totals: dict[str, int] = {}
        for per_source in counts.values():
            for status, count in per_source.items():
                totals[status] = totals.get(status, 0) + count
        return DirectoryOverview(
            sources=[
                source_view(
                    source,
                    settings,
                    tenant_slug,
                    counts.get(source.id),
                    applied.get(source.id),
                    last_status.get(source.id),
                    colours[source.id],
                )
                for source in sources
            ],
            employees_active=totals.get("active", 0),
            employees_missing=totals.get("missing", 0),
            employees_left=totals.get("left", 0),
            employees_with_account=int(with_account or 0),
            employees_awaiting=int(awaiting or 0),
            last_applied_at=max(applied.values()) if applied else None,
            unresolved=[
                UnresolvedReference.model_validate(item)
                for item in unresolved_references(records)[:200]
            ],
        )


async def list_runs(
    tenant_id: uuid.UUID, session: AsyncSession, source_id: uuid.UUID | None = None
) -> list[DirectoryRunSummary]:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        statement = select(DirectoryRun).where(DirectoryRun.tenant_id == tenant_id)
        if source_id is not None:
            statement = statement.where(DirectoryRun.source_id == source_id)
        runs = (
            await session.scalars(statement.order_by(DirectoryRun.created_at.desc()).limit(30))
        ).all()
        return [
            DirectoryRunSummary(
                id=run.id,
                source_id=run.source_id,
                file_name=run.file_name,
                source=run.source,
                status=run.status,
                created_at=run.created_at,
                summary=run.summary,
                report=run.report,
            )
            for run in runs
        ]


def employee_summary(
    employee: DirectoryEmployee,
    manager_name: str | None,
    hod_name: str | None,
    organisation: str,
    approvers: set[str],
) -> DirectoryEmployeeSummary:
    edited = bool(employee.department_override)
    return DirectoryEmployeeSummary(
        employee_id=employee.employee_id,
        display_name=employee.display_name,
        email=employee.email,
        location=employee.location,
        department=employee.effective_department,
        hr_department=employee.department,
        department_edited=edited,
        # The HR sub-department belongs to the HR department, so it is hidden after an edit.
        sub_department="" if edited else employee.sub_department,
        source_id=employee.source_id,
        organisation=organisation,
        manager_employee_id=employee.manager_employee_id,
        manager_name=manager_name or employee.manager_name or None,
        hod_employee_id=employee.hod_employee_id,
        hod_name=hod_name or employee.hod_name or None,
        status=employee.status,
        has_account=employee.user_id is not None,
        access_review=employee.access_review,
        is_approver=employee.employee_id in approvers,
    )


async def _approver_ids(session: AsyncSession, tenant_id: uuid.UUID) -> set[str]:
    rows = (
        await session.execute(
            select(DirectoryEmployee.manager_employee_id, DirectoryEmployee.hod_employee_id).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.status == "active"
            )
        )
    ).all()
    return {value for row in rows for value in row if value}


def _with_people(tenant_id: uuid.UUID):
    manager = aliased(DirectoryEmployee)
    hod = aliased(DirectoryEmployee)
    return (
        select(DirectoryEmployee, manager.display_name, hod.display_name, DirectorySource.name)
        .join(DirectorySource, DirectorySource.id == DirectoryEmployee.source_id)
        .outerjoin(
            manager,
            (manager.tenant_id == tenant_id)
            & (manager.employee_id == DirectoryEmployee.manager_employee_id),
        )
        .outerjoin(
            hod,
            (hod.tenant_id == tenant_id) & (hod.employee_id == DirectoryEmployee.hod_employee_id),
        )
        .where(DirectoryEmployee.tenant_id == tenant_id)
    )


async def search_employees(
    tenant_id: uuid.UUID,
    query: str,
    session: AsyncSession,
    limit: int = 50,
    review: str | None = None,
    source_id: uuid.UUID | None = None,
) -> list[DirectoryEmployeeSummary]:
    """Directory rows. ``review`` limits to one verification state, current employees only."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        statement = (
            _with_people(tenant_id)
            .order_by(DirectoryEmployee.status, DirectoryEmployee.display_name)
            .limit(limit)
        )
        if source_id is not None:
            statement = statement.where(DirectoryEmployee.source_id == source_id)
        if review in REVIEW_STATES:
            # Only people in the latest HR file can be verified.
            statement = statement.where(
                DirectoryEmployee.access_review == review, DirectoryEmployee.status == "active"
            )
        term = query.strip()
        if term:
            pattern = f"%{term}%"
            statement = statement.where(
                DirectoryEmployee.display_name.ilike(pattern)
                | DirectoryEmployee.employee_id.ilike(pattern)
                | DirectoryEmployee.email.ilike(pattern)
                | DirectoryEmployee.department.ilike(pattern)
                | DirectoryEmployee.department_override.ilike(pattern)
                | DirectorySource.name.ilike(pattern)
            )
        approvers = await _approver_ids(session, tenant_id)
        return [
            employee_summary(employee, manager_name, hod_name, organisation, approvers)
            for employee, manager_name, hod_name, organisation in (
                await session.execute(statement)
            ).all()
        ]


async def hr_profiles_by_user(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[uuid.UUID, DirectoryEmployeeSummary]:
    """HR details for every member linked to a directory row (used by People)."""
    rows = (
        await session.execute(
            _with_people(tenant_id)
            .where(DirectoryEmployee.user_id.is_not(None))
            # A current record wins over a "left" one for the same account.
            .order_by((DirectoryEmployee.status == "left").desc())
        )
    ).all()
    approvers = await _approver_ids(session, tenant_id)
    profiles: dict[uuid.UUID, DirectoryEmployeeSummary] = {}
    for employee, manager_name, hod_name, organisation in rows:
        assert employee.user_id is not None
        profiles[employee.user_id] = employee_summary(
            employee, manager_name, hod_name, organisation, approvers
        )
    return profiles


async def account_link_conflict(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    employee_number: str | None,
    employee_id: str | None = None,
) -> str | None:
    """Why an account must not be linked to (or reactivated for) an HR employee, if it must not.

    One account belongs to one HR employee ID: an account that carries a different employee
    number, or that another directory record already points to, is refused.
    """
    holders = (
        await session.scalars(
            select(DirectoryEmployee.employee_id).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.user_id == user_id
            )
        )
    ).all()
    if employee_id is None:
        if len(set(holders)) > 1:
            return (
                "This account is linked to several HR employees ("
                + ", ".join(sorted(set(holders)))
                + "). Resolve it in the HR directory first."
            )
        if employee_number and holders and holders[0] != employee_number:
            return f"This account belongs to employee {employee_number}, not {holders[0]}."
        return None
    if employee_number and employee_number != employee_id:
        return f"This account belongs to employee {employee_number}."
    others = sorted({holder for holder in holders if holder != employee_id})
    if others:
        return f"This account belongs to employee {others[0]}."
    return None


async def verify_employees(
    *,
    tenant_id: uuid.UUID,
    employee_ids: list[str],
    role_key: str,
    actor: SessionIdentity,
    settings: Settings,
    session: AsyncSession,
) -> VerifyEmployeesResult:
    """An administrator confirms HR employees should get access: invite them now."""
    from app.domains.tenants.controllers import _queue_invitation

    now = datetime.now(UTC)
    invited: list[VerifyOutcome] = []
    linked: list[VerifyOutcome] = []
    skipped: list[VerifyOutcome] = []
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        tenant = await session.get(Tenant, tenant_id)
        assert tenant is not None
        domains = dict(
            (
                await session.execute(
                    select(DirectorySource.id, DirectorySource.allowed_email_domains).where(
                        DirectorySource.tenant_id == tenant_id
                    )
                )
            ).all()
        )
        role = await tenant_repository.get_role(session, tenant_id, role_key)
        records = (
            await session.scalars(
                select(DirectoryEmployee)
                .where(
                    DirectoryEmployee.tenant_id == tenant_id,
                    DirectoryEmployee.employee_id.in_(set(employee_ids)),
                )
                .order_by(DirectoryEmployee.display_name)
                .with_for_update()
            )
        ).all()
        found = {record.employee_id for record in records}
        skipped.extend(
            VerifyOutcome(employee_id=missing, name=missing, reason="Not in the HR directory.")
            for missing in sorted(set(employee_ids) - found)
        )
        for record in records:
            outcome = VerifyOutcome(employee_id=record.employee_id, name=record.display_name)
            if record.status != "active":
                outcome.reason = (
                    "Left per HR."
                    if record.status == "left"
                    else "Missing from the latest HR file."
                )
                skipped.append(outcome)
                continue
            if not record.email or not _domain_allowed(
                record.email, list(domains.get(record.source_id) or [])
            ):
                outcome.reason = "No allowed company email in the HR file."
                skipped.append(outcome)
                continue
            if role is None:
                outcome.reason = "The selected role is unavailable."
                skipped.append(outcome)
                continue
            existing = (
                await session.execute(
                    select(Membership, User)
                    .join(User, User.id == Membership.user_id)
                    .where(
                        Membership.tenant_id == tenant_id,
                        func.lower(User.email) == record.email.casefold(),
                    )
                )
            ).one_or_none()
            if existing is not None:
                conflict = await account_link_conflict(
                    session,
                    tenant_id,
                    existing[1].id,
                    existing[0].employee_number,
                    record.employee_id,
                )
                if conflict:
                    outcome.reason = conflict
                    skipped.append(outcome)
                    continue
            if existing is not None and existing[0].status != MembershipStatus.INACTIVE:
                membership, user = existing
                record.user_id = user.id
                membership.employee_number = record.employee_id
                record.access_review = "approved"
                record.reviewed_at = now
                record.reviewed_by_user_id = actor.user.id
                outcome.reason = (
                    "Already invited."
                    if membership.status == MembershipStatus.INVITED
                    else "Already has access."
                )
                linked.append(outcome)
                continue
            if existing is not None and existing[0].provisioned_by != "hr_directory":
                outcome.reason = "Account was deactivated by hand. Reactivate it in People."
                skipped.append(outcome)
                continue
            await _queue_invitation(
                session,
                tenant_id=tenant_id,
                tenant_name=tenant.name,
                email=record.email,
                display_name=record.display_name,
                inviter=actor,
                role=role,
                settings=settings,
                provisioned_by="hr_directory",
            )
            membership, user = (
                await session.execute(
                    select(Membership, User)
                    .join(User, User.id == Membership.user_id)
                    .where(
                        Membership.tenant_id == tenant_id,
                        func.lower(User.email) == record.email.casefold(),
                    )
                )
            ).one()
            membership.employee_number = record.employee_id
            record.user_id = user.id
            record.access_review = "approved"
            record.reviewed_at = now
            record.reviewed_by_user_id = actor.user.id
            invited.append(outcome)
        if invited or linked:
            from app.domains.directory.org_sync import apply_hr_profiles

            await session.flush()
            await apply_hr_profiles(session, tenant_id)
            record_audit_event(
                session,
                tenant_id=tenant_id,
                actor_user_id=actor.user.id,
                subject_user_id=None,
                event_type="directory.employees_verified",
                entity_type="tenant",
                entity_id=tenant_id,
                entity_reference="HR directory",
                summary=(
                    f"Verified {len(invited) + len(linked)} HR employee(s); "
                    f"{len(invited)} invited as {role.name if role else role_key}."
                ),
                details={
                    "role_key": role_key,
                    "invited": [item.employee_id for item in invited],
                    "linked": [item.employee_id for item in linked],
                    "skipped": [item.employee_id for item in skipped],
                },
            )
        return VerifyEmployeesResult(invited=invited, linked=linked, skipped=skipped)


async def exclude_employees(
    *,
    tenant_id: uuid.UUID,
    employee_ids: list[str],
    actor: SessionIdentity,
    session: AsyncSession,
) -> int:
    """Mark HR employees as "do not invite". Only those still awaiting verification."""
    now = datetime.now(UTC)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        records = (
            await session.scalars(
                select(DirectoryEmployee)
                .where(
                    DirectoryEmployee.tenant_id == tenant_id,
                    DirectoryEmployee.employee_id.in_(set(employee_ids)),
                    DirectoryEmployee.access_review == "pending",
                )
                .with_for_update()
            )
        ).all()
        for record in records:
            record.access_review = "excluded"
            record.reviewed_at = now
            record.reviewed_by_user_id = actor.user.id
        if records:
            record_audit_event(
                session,
                tenant_id=tenant_id,
                actor_user_id=actor.user.id,
                subject_user_id=None,
                event_type="directory.employees_excluded",
                entity_type="tenant",
                entity_id=tenant_id,
                entity_reference="HR directory",
                summary=f"Marked {len(records)} HR employee(s) as not to be invited.",
                details={"employee_ids": [record.employee_id for record in records]},
            )
        return len(records)
