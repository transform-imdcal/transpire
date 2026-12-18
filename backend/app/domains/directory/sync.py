"""Apply an HR employee report to the workspace, idempotently and safely.

Idempotency works at three levels:
- file: a SHA-256 of the file; a file already applied is recorded as a duplicate and skipped.
- row: each employee's normalised fields are hashed; unchanged rows cause no writes.
- effect: deactivations and approval re-routing are driven by state, so re-running the
  same file (for example after a crash) changes nothing further.

The sync never invites anyone: new employees wait as "pending" until an administrator
verifies them (``verify_employees``), which is what queues their invitations.

Guards against the classic HR-sync failures: a truncated file never deactivates people
(large drops are blocked unless forced), an employee must be absent from two consecutive
files before access is removed, accounts created by hand are never deactivated, roles are
never changed, and a workspace always keeps one active Workspace Owner.

A workspace can have several sources (the parent company and subsidiaries). Each run belongs
to one source and judges "missing" and "left" only among that source's own rows. Employee IDs
are unique across the group, so an ID already owned by another source is refused, and an
email reported by two sources stays with the primary source.
"""

import hashlib
import os
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.department_heads import check_department_heads
from app.domains.configuration.models import WorkflowVersion
from app.domains.configuration.org import load_org_catalog
from app.domains.directory.models import (
    DirectoryEmployee,
    DirectoryRun,
    DirectorySource,
    DirectorySourceDepartment,
)
from app.domains.directory.org_sync import (
    apply_record_to_member,
    ensure_org_from_directory,
    fill_missing_org_on_records,
)
from app.domains.directory.parser import (
    ColumnsChangedError,
    EmployeeRow,
    ReportFormatError,
    describe_rule,
    name_matches,
    parse_report,
)
from app.domains.directory.schemas import DirectoryRunSummary
from app.domains.ideas.approval_notifications import dispatch_approval_notifications
from app.domains.ideas.approval_routing import activate_next_step, reroute_pending
from app.domains.ideas.models import Idea, IdeaApprovalStage, IdeaStatus
from app.domains.identity.models import InvitationToken, Membership, MembershipStatus, User
from app.domains.identity.repositories import SQLAlchemyIdentityRepository
from app.domains.identity.schemas import SessionIdentity
from app.domains.tenants.repositories import SQLAlchemyTenantRepository

LEAVE_AFTER_MISSING_RUNS = 2
MAX_VERIFY_PER_REQUEST = 500
REPORT_LIST_LIMIT = 200
SETTLE_SECONDS = 60
PRIMARY_SLUG = "primary"
# Folder names a source slug may not take: they hold the processed and rejected copies.
RESERVED_SLUGS = frozenset({PRIMARY_SLUG, "processed", "rejected"})

tenant_repository = SQLAlchemyTenantRepository()
identity_repository = SQLAlchemyIdentityRepository()


class DirectoryRunBlocked(Exception):
    pass


class SourceNotFoundError(Exception):
    pass


HR_FIELDS = (
    "first_name",
    "middle_name",
    "last_name",
    "email",
    "location",
    "department",
    "sub_department",
    "manager_employee_id",
    "hod_employee_id",
    "manager_name",
    "hod_name",
)


@dataclass
class Plan:
    new: list[EmployeeRow] = field(default_factory=list)
    changed: list[tuple[EmployeeRow, DirectoryEmployee, list[str]]] = field(default_factory=list)
    returning: list[EmployeeRow] = field(default_factory=list)
    unchanged: int = 0
    newly_missing: list[DirectoryEmployee] = field(default_factory=list)
    leaving: list[DirectoryEmployee] = field(default_factory=list)


def _domain_allowed(email: str, allowed_domains: list[str]) -> bool:
    if not allowed_domains:
        return True
    domain = email.rsplit("@", 1)[-1]
    return any(domain == allowed or domain.endswith(f".{allowed}") for allowed in allowed_domains)


async def get_source(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    source_id: uuid.UUID | None,
    *,
    lock: bool = False,
) -> DirectorySource:
    """The given source, or the workspace's primary source when ``source_id`` is None."""
    statement = select(DirectorySource).where(DirectorySource.tenant_id == tenant_id)
    statement = statement.where(
        DirectorySource.id == source_id if source_id else DirectorySource.is_primary.is_(True)
    )
    source = await session.scalar(statement.with_for_update() if lock else statement)
    if source is None:
        if source_id is None:
            return await ensure_primary_source(session, tenant_id)
        raise SourceNotFoundError
    return source


async def ensure_primary_source(session: AsyncSession, tenant_id: uuid.UUID) -> DirectorySource:
    """Every workspace has a primary source; create it on first use."""
    from app.domains.tenants.models import Tenant

    tenant = await session.get(Tenant, tenant_id)
    source = DirectorySource(
        tenant_id=tenant_id,
        name=(tenant.name if tenant else "Primary")[:120],
        slug=PRIMARY_SLUG,
        is_primary=True,
        allowed_email_domains=[],
        max_drop_percent=10,
        retention_days=90,
    )
    session.add(source)
    await session.flush()
    return source


async def source_departments(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> tuple[str, list[str]]:
    """The departments a person of this source can be given, and where they come from.

    ``("hr", ...)`` when the source's HR file has departments: only those, never custom ones.
    ``("admin", ...)`` when it has none: the list administrators keep for the source.
    """
    hr = (
        await session.scalars(
            select(DirectoryEmployee.department)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.source_id == source_id,
                DirectoryEmployee.status == "active",
                DirectoryEmployee.department != "",
            )
            .distinct()
        )
    ).all()
    if hr:
        return "hr", sorted(hr, key=str.casefold)
    added = (
        await session.scalars(
            select(DirectorySourceDepartment.name).where(
                DirectorySourceDepartment.tenant_id == tenant_id,
                DirectorySourceDepartment.source_id == source_id,
            )
        )
    ).all()
    return "admin", sorted(added, key=str.casefold)


def _fallback_name(record: DirectoryEmployee, referenced: dict[str, str]) -> str:
    own = " ".join(part for part in (record.first_name, record.last_name) if part)
    if own:
        return own
    if referenced.get(record.employee_id):
        return referenced[record.employee_id]
    if record.email:
        return record.email.split("@", 1)[0]
    return record.employee_id


def refresh_display_names(records: list[DirectoryEmployee]) -> None:
    """Own name, else the RM/HoD name printed next to their ID elsewhere, else the email."""
    referenced: dict[str, str] = {}
    for record in sorted(records, key=lambda item: item.status != "active"):
        for employee_id, name in (
            (record.manager_employee_id, record.manager_name),
            (record.hod_employee_id, record.hod_name),
        ):
            if employee_id and name and employee_id not in referenced:
                referenced[employee_id] = name
    for record in records:
        name = _fallback_name(record, referenced)[:200]
        if record.display_name != name:
            record.display_name = name


def unresolved_references(records: list[DirectoryEmployee]) -> list[dict[str, object]]:
    """RM/HoD IDs that current employees point to but that no source contains."""
    known = {record.employee_id for record in records}
    found: dict[str, dict[str, object]] = {}
    for record in records:
        if record.status != "active":
            continue
        for employee_id, name, label in (
            (record.manager_employee_id, record.manager_name, "Reporting manager"),
            (record.hod_employee_id, record.hod_name, "HoD"),
        ):
            if not employee_id or employee_id in known:
                continue
            entry = found.setdefault(
                employee_id,
                {"employee_id": employee_id, "name": name or "", "roles": [], "employees": 0},
            )
            if label not in entry["roles"]:  # type: ignore[operator]
                entry["roles"].append(label)  # type: ignore[union-attr]
            entry["employees"] = int(entry["employees"]) + 1  # type: ignore[call-overload]
            if name and not entry["name"]:
                entry["name"] = name
    return sorted(found.values(), key=lambda item: (-int(item["employees"]), item["employee_id"]))  # type: ignore[call-overload]


def _plan(rows: list[EmployeeRow], existing: dict[str, DirectoryEmployee]) -> Plan:
    plan = Plan()
    present = set()
    for row in rows:
        present.add(row.employee_id)
        record = existing.get(row.employee_id)
        if record is None:
            plan.new.append(row)
        elif record.status != "active":
            plan.returning.append(row)
        elif record.row_hash != row.row_hash:
            fields = [
                name
                for name in HR_FIELDS
                if (getattr(record, name) or None) != (getattr(row, name) or None)
            ]
            plan.changed.append((row, record, fields))
        else:
            plan.unchanged += 1
    for employee_id, record in existing.items():
        if employee_id in present or record.status == "left":
            continue
        if record.missing_runs + 1 >= LEAVE_AFTER_MISSING_RUNS:
            plan.leaving.append(record)
        else:
            plan.newly_missing.append(record)
    return plan


def _people(rows: list[EmployeeRow] | list[DirectoryEmployee]) -> list[dict[str, str]]:
    return [
        {"employee_id": row.employee_id, "name": row.display_name}
        for row in rows[:REPORT_LIST_LIMIT]
    ]


def _summary(run: DirectoryRun) -> DirectoryRunSummary:
    return DirectoryRunSummary(
        id=run.id,
        source_id=run.source_id,
        file_name=run.file_name,
        source=run.source,
        status=run.status,
        created_at=run.created_at,
        summary=run.summary,
        report=run.report,
    )


async def _members_by_email(
    session: AsyncSession, tenant_id: uuid.UUID
) -> dict[str, tuple[Membership, User]]:
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.tenant_id == tenant_id)
        )
    ).all()
    return {user.email.casefold(): (membership, user) for membership, user in rows}


async def _deactivate(
    session: AsyncSession, tenant_id: uuid.UUID, membership: Membership, user: User, now: datetime
) -> str | None:
    """Remove access for a leaver. Returns a reason when it was not safe to do so."""
    from app.domains.tenants.controllers import _discard_queued_invitation_emails

    owners = await tenant_repository.lock_active_owner_membership_ids(session, tenant_id)
    if membership.id in owners and len(owners) <= 1:
        return "is the last active Workspace Owner"
    membership.status = MembershipStatus.INACTIVE
    await identity_repository.revoke_user_sessions(session, tenant_id, user.id, now)
    await session.execute(
        update(InvitationToken)
        .where(
            InvitationToken.tenant_id == tenant_id,
            InvitationToken.email == user.email,
            InvitationToken.accepted_at.is_(None),
            InvitationToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    await _discard_queued_invitation_emails(session, tenant_id, recipient=user.email)
    return None


async def reroute_open_approvals(
    session: AsyncSession, tenant_id: uuid.UUID, settings: Settings, now: datetime
) -> list[str]:
    """Re-resolve the active step of every idea awaiting approval."""
    from app.domains.ideas.controllers import complete_approval

    notes: list[str] = []
    ideas = (
        await session.scalars(
            select(Idea)
            .where(
                Idea.tenant_id == tenant_id,
                Idea.status == IdeaStatus.SUBMITTED,
                Idea.id.in_(
                    select(IdeaApprovalStage.idea_id).where(
                        IdeaApprovalStage.tenant_id == tenant_id,
                        IdeaApprovalStage.status == "pending",
                    )
                ),
            )
            .with_for_update()
        )
    ).all()
    for idea in ideas:
        version = (
            await session.get(WorkflowVersion, idea.workflow_version_id)
            if idea.workflow_version_id
            else None
        )
        if version is None:
            continue
        result = await reroute_pending(session, idea, version, now)
        notes.extend(result.notes)
        if result.step_skipped_at is not None:
            round_number = await session.scalar(
                select(IdeaApprovalStage.round_number)
                .where(
                    IdeaApprovalStage.tenant_id == tenant_id, IdeaApprovalStage.idea_id == idea.id
                )
                .order_by(IdeaApprovalStage.round_number.desc())
                .limit(1)
            )
            if not await activate_next_step(
                session,
                idea,
                version,
                int(round_number or 1),
                after_order=result.step_skipped_at,
                now=now,
            ):
                await complete_approval(session, tenant_id, idea, settings)
                notes.append(f"{idea.reference}: no further approvers, approval completed.")
        if result.notes:
            await dispatch_approval_notifications(session, idea, settings)
    return notes


async def run_directory_sync(
    *,
    tenant_id: uuid.UUID,
    content: bytes,
    file_name: str,
    source: str,
    actor: SessionIdentity | None,
    settings: Settings,
    session: AsyncSession,
    apply: bool,
    force: bool = False,
    file_mtime: float | None = None,
    source_id: uuid.UUID | None = None,
    skipped_files: list[str] | None = None,
) -> DirectoryRunSummary:
    """Apply (or preview) one HR file for one directory source.

    ``source`` is how the file arrived (upload, inbox, sftp); ``source_id`` is the directory
    source it belongs to, the workspace's primary source when omitted. ``skipped_files`` names
    newer reports that were passed over for this one (SFTP takes only the newest); the run's
    report lists them.

    A file whose name does not fit the source's file-name rule is rejected when it arrives by inbox
    or SFTP. An upload is the administrator's own choice, so it only carries a warning.
    """
    now = datetime.now(UTC)
    sha = hashlib.sha256(content).hexdigest()
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"), {"key": f"directory:{tenant_id}"}
        )
        feed = await get_source(session, tenant_id, source_id, lock=True)
        rule = describe_rule((feed.file_name_pattern or "").strip(), feed.file_name_match)
        name_fits = name_matches(file_name, feed.file_name_pattern, feed.file_name_match)
        name_warning = (
            f"{file_name} does not match the {rule} of {feed.name}. "
            "Check that this is the right source."
        )

        def record(
            status: str, summary: dict[str, object], report: dict[str, object]
        ) -> DirectoryRun:
            if skipped_files:
                report = {**report, "skipped_files": skipped_files[:REPORT_LIST_LIMIT]}
            if not name_fits and source == "upload":
                report = {**report, "name_warning": name_warning}
            run = DirectoryRun(
                tenant_id=tenant_id,
                source_id=feed.id,
                file_name=file_name[:255],
                file_sha256=sha,
                source=source,
                status=status,
                summary=summary,
                report=report,
                actor_user_id=actor.user.id if actor else None,
                created_at=now,
            )
            session.add(run)
            return run

        if not name_fits and source != "upload":
            run = record(
                "rejected",
                {},
                {
                    "message": f"{file_name} does not match the {rule} of {feed.name}, "
                    "so it was not applied.",
                    "name_mismatch": True,
                },
            )
            await session.flush()
            return _summary(run)

        last_applied = await session.scalar(
            select(DirectoryRun)
            .where(
                DirectoryRun.tenant_id == tenant_id,
                DirectoryRun.source_id == feed.id,
                DirectoryRun.status == "applied",
            )
            .order_by(DirectoryRun.created_at.desc())
            .limit(1)
        )
        if apply and await session.scalar(
            select(DirectoryRun.id).where(
                DirectoryRun.tenant_id == tenant_id,
                DirectoryRun.source_id == feed.id,
                DirectoryRun.file_sha256 == sha,
                DirectoryRun.status == "applied",
            )
        ):
            run = record("duplicate", {}, {"message": "This exact file was already applied."})
            await session.flush()
            return _summary(run)
        if (
            apply
            and file_mtime is not None
            and last_applied is not None
            and float(last_applied.summary.get("file_mtime") or 0) > file_mtime
        ):
            run = record(
                "rejected",
                {"file_mtime": file_mtime},
                {"message": "This file is older than the last applied HR file, so it was ignored."},
            )
            await session.flush()
            return _summary(run)

        changed_columns = (
            f"The columns in this file changed. Review the column mapping for {feed.name}."
        )
        try:
            parsed = parse_report(content, file_name, feed.column_mapping or None)
        except ColumnsChangedError as error:
            run = record("rejected", {}, {"message": str(error), "columns_changed": True})
            await session.flush()
            return _summary(run)
        except ReportFormatError as error:
            run = record("rejected", {}, {"message": str(error)})
            await session.flush()
            return _summary(run)
        if (
            feed.column_mapping
            and feed.header_fingerprint
            and parsed.fingerprint != feed.header_fingerprint
        ):
            run = record("rejected", {}, {"message": changed_columns, "columns_changed": True})
            await session.flush()
            return _summary(run)

        issues = parsed.issue_dicts()
        for row in parsed.rows:
            if row.email and not _domain_allowed(row.email, feed.allowed_email_domains):
                issues.append(
                    {
                        "line": row.line,
                        "employee_id": row.employee_id,
                        "severity": "warning",
                        "message": f"{row.email} is not an allowed company domain; not invited.",
                    }
                )
                row.email = None
                row.row_hash = row.fingerprint()

        all_records = (
            await session.scalars(
                select(DirectoryEmployee)
                .where(DirectoryEmployee.tenant_id == tenant_id)
                .with_for_update()
            )
        ).all()
        source_names = dict(
            (
                await session.execute(
                    select(DirectorySource.id, DirectorySource.name).where(
                        DirectorySource.tenant_id == tenant_id
                    )
                )
            ).all()
        )
        existing = {item.employee_id: item for item in all_records if item.source_id == feed.id}
        elsewhere = {item.employee_id: item for item in all_records if item.source_id != feed.id}
        review: list[dict[str, str]] = []
        transfers: list[DirectoryEmployee] = []

        # IDs are unique across the group: an ID another source still reports is refused.
        # Someone who has left the other source has moved here (for example a transfer).
        kept_rows: list[EmployeeRow] = []
        for row in parsed.rows:
            other = elsewhere.get(row.employee_id)
            if other is None:
                kept_rows.append(row)
            elif other.status == "left":
                transfers.append(other)
                existing[row.employee_id] = other
                kept_rows.append(row)
            else:
                owner = source_names.get(other.source_id, "another source")
                issues.append(
                    {
                        "line": row.line,
                        "employee_id": row.employee_id,
                        "severity": "error",
                        "message": f"{row.employee_id} is already in {owner}; row ignored.",
                    }
                )
                review.append(
                    {
                        "employee_id": row.employee_id,
                        "name": row.display_name,
                        "reason": f"{row.employee_id} is already in {owner}.",
                    }
                )
        parsed.rows = kept_rows

        # The same email from two sources stays with the primary source's row.
        other_emails = {
            item.email: item
            for item in all_records
            if item.source_id != feed.id
            and item.email
            and item.status != "left"
            and item.employee_id not in {row.employee_id for row in kept_rows}
        }
        email_moves: list[tuple[EmployeeRow, DirectoryEmployee]] = []
        for row in parsed.rows:
            other = other_emails.get(row.email) if row.email else None
            if other is None:
                continue
            owner = source_names.get(other.source_id, "another source")
            if feed.is_primary:
                email_moves.append((row, other))
                review.append(
                    {
                        "employee_id": other.employee_id,
                        "name": other.display_name,
                        "reason": (
                            f"{row.email} is {row.employee_id}'s email in {feed.name}; "
                            f"removed from {other.employee_id} in {owner}."
                        ),
                    }
                )
            else:
                review.append(
                    {
                        "employee_id": row.employee_id,
                        "name": row.display_name,
                        "reason": (
                            f"{row.email} already belongs to {other.employee_id} in {owner}; "
                            "ignored for this row."
                        ),
                    }
                )
                # The hash keeps the file's email, so the row does not show as changed on
                # every run while the conflict lasts.
                row.email = None

        plan = _plan(parsed.rows, existing)
        active_before = sum(1 for item in existing.values() if item.status == "active")
        absent = len(plan.newly_missing) + len(plan.leaving)
        summary: dict[str, object] = {
            "rows": len(parsed.rows),
            "new": len(plan.new),
            "changed": len(plan.changed),
            "returning": len(plan.returning),
            "unchanged": plan.unchanged,
            "missing": len(plan.newly_missing),
            "leaving": len(plan.leaving),
            "issues": len(issues),
            "file_mtime": file_mtime,
        }
        report: dict[str, object] = {
            "source_name": feed.name,
            "issues": issues[:REPORT_LIST_LIMIT],
            "new": _people(plan.new),
            "changed": [
                {"employee_id": row.employee_id, "name": row.display_name, "fields": fields}
                for row, _, fields in plan.changed[:REPORT_LIST_LIMIT]
            ],
            "returning": _people(plan.returning),
            "missing": _people(plan.newly_missing),
            "leaving": _people(plan.leaving),
        }
        drop_ratio = absent / active_before if active_before else 0.0
        if active_before and absent >= 5 and drop_ratio * 100 > feed.max_drop_percent and not force:
            report["message"] = (
                f"{absent} of {active_before} active employees of {feed.name} are missing from "
                f"this file ({drop_ratio:.0%}). That looks like a truncated export, so nothing was "
                "applied. Check the file, or apply it with “Apply anyway” if the drop is real."
            )
            run = record("rejected", summary, report)
            await session.flush()
            return _summary(run)
        if not apply:
            report["review"] = review[:REPORT_LIST_LIMIT]
            run = record("previewed", summary, report)
            await session.flush()
            return _summary(run)

        # Directory rows -------------------------------------------------------------------
        for _row, other in email_moves:
            other.email = None
        for item in transfers:
            item.source_id = feed.id
        for row in plan.new:
            session.add(
                DirectoryEmployee(
                    tenant_id=tenant_id,
                    source_id=feed.id,
                    employee_id=row.employee_id,
                    first_name=row.first_name,
                    middle_name=row.middle_name,
                    last_name=row.last_name,
                    display_name=row.display_name,
                    email=row.email,
                    location=row.location,
                    department=row.department,
                    sub_department=row.sub_department,
                    manager_employee_id=row.manager_employee_id,
                    hod_employee_id=row.hod_employee_id,
                    manager_name=row.manager_name,
                    hod_name=row.hod_name,
                    row_hash=row.row_hash,
                    status="active",
                    last_seen_at=now,
                )
            )
        email_changes: list[dict[str, str]] = []
        department_replaced: list[dict[str, str]] = []
        for row, record_, fields in plan.changed + [
            (row, existing[row.employee_id], []) for row in plan.returning
        ]:
            if "email" in fields and record_.user_id is not None:
                email_changes.append(
                    {
                        "employee_id": row.employee_id,
                        "name": row.display_name,
                        "from": record_.email or "",
                        "to": row.email or "",
                    }
                )
            if (
                record_.department_override
                and row.department
                and row.department != record_.department
            ):
                # HR wins: a new department from HR replaces the administrator's edit.
                department_replaced.append(
                    {
                        "employee_id": row.employee_id,
                        "name": row.display_name,
                        "from": record_.department_override,
                        "to": row.department,
                    }
                )
                record_.department_override = None
                record_.department_override_by_user_id = None
                record_.department_override_at = None
            for name in (*HR_FIELDS, "row_hash"):
                setattr(record_, name, getattr(row, name))
            record_.status = "active"
            record_.missing_runs = 0
        present_ids = {row.employee_id for row in parsed.rows}
        await session.execute(
            update(DirectoryEmployee)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.source_id == feed.id,
                DirectoryEmployee.employee_id.in_(present_ids),
            )
            .values(last_seen_at=now)
        )
        for record_ in plan.newly_missing:
            record_.status = "missing"
            record_.missing_runs += 1
        for record_ in plan.leaving:
            record_.status = "left"
            record_.missing_runs += 1
        if not feed.column_mapping:
            # Pin the columns this file was read with: a later change is caught, not guessed.
            feed.column_mapping = parsed.mapping
            feed.header_fingerprint = parsed.fingerprint
        await session.flush()

        # Accounts ---------------------------------------------------------------------------
        # The sync never invites anyone. Employees who already have an account are linked
        # to it; everyone else waits as "pending" until an administrator verifies them
        # (People, or the HR directory page), which is what sends the invitation.
        records = list(
            (
                await session.scalars(
                    select(DirectoryEmployee).where(DirectoryEmployee.tenant_id == tenant_id)
                )
            ).all()
        )
        refresh_display_names(records)
        directory = {record_.employee_id: record_ for record_ in records}
        # Every HR location and department becomes a Site / Department if it isn't one yet.
        org_changes = await ensure_org_from_directory(session, tenant_id)
        org = await load_org_catalog(session, tenant_id)
        members = await _members_by_email(session, tenant_id)
        by_user = {user.id: (membership, user) for membership, user in members.values()}
        numbers = {
            membership.employee_number: membership.id
            for membership, _ in members.values()
            if membership.employee_number
        }
        # One account belongs to one employee ID: a current record claims it before a past one.
        claimed: dict[uuid.UUID, str] = {}
        for record_ in sorted(records, key=lambda item: item.status != "active"):
            if record_.user_id is not None:
                claimed.setdefault(record_.user_id, record_.employee_id)
        returning_ids = {row.employee_id for row in plan.returning}
        for record_ in sorted(records, key=lambda item: item.status != "active"):
            if record_.email and record_.user_id is None and record_.email in members:
                membership, user = members[record_.email]
                owner = claimed.get(user.id)
                if owner is None and membership.employee_number in (None, record_.employee_id):
                    record_.user_id = user.id
                    claimed[user.id] = record_.employee_id
                elif record_.status == "active":
                    review.append(
                        {
                            "employee_id": record_.employee_id,
                            "name": record_.display_name,
                            "reason": (
                                f"The account for {record_.email} belongs to employee "
                                f"{owner or membership.employee_number}; not linked."
                            ),
                        }
                    )
            if record_.user_id is None:
                continue
            match = by_user.get(record_.user_id)
            if match is None:
                continue
            membership, user = match
            if (
                membership.employee_number != record_.employee_id
                and claimed.get(record_.user_id) == record_.employee_id
                and numbers.get(record_.employee_id) in (None, membership.id)
            ):
                if membership.employee_number:
                    numbers.pop(membership.employee_number, None)
                membership.employee_number = record_.employee_id
                numbers[record_.employee_id] = membership.id
            # Name, site and department come from the HR file; the person can't change them.
            if record_.status == "active" and claimed.get(record_.user_id) == record_.employee_id:
                apply_record_to_member(org, record_, membership, user)
            if membership.status != MembershipStatus.INACTIVE:
                if record_.access_review != "approved":
                    record_.access_review = "approved"
                    record_.reviewed_at = now
            elif (
                record_.employee_id in returning_ids and membership.provisioned_by == "hr_directory"
            ):
                # Back in the HR file after their access was removed: verify again.
                record_.access_review = "pending"

        await session.flush()
        # Ideas and charters saved without a site/department take the submitter's HR ones.
        records_filled = await fill_missing_org_on_records(session, tenant_id)

        awaiting = [
            record_
            for record_ in sorted(
                (item for item in records if item.source_id == feed.id),
                key=lambda item: item.display_name,
            )
            if record_.status == "active" and record_.access_review == "pending"
        ]

        deactivated: list[dict[str, str]] = []
        for record_ in plan.leaving:
            if record_.user_id is None:
                continue
            match = by_user.get(record_.user_id)
            if match is None or match[0].status == MembershipStatus.INACTIVE:
                continue
            if claimed.get(record_.user_id) != record_.employee_id:
                continue  # the account belongs to a current employee record
            membership, user = match
            if membership.provisioned_by != "hr_directory":
                review.append(
                    {
                        "employee_id": record_.employee_id,
                        "name": record_.display_name,
                        "reason": "Left per HR, but the account was created by hand. Review it.",
                    }
                )
                continue
            blocked = await _deactivate(session, tenant_id, membership, user, now)
            if blocked:
                review.append(
                    {
                        "employee_id": record_.employee_id,
                        "name": record_.display_name,
                        "reason": f"Left per HR, but {blocked}. Access kept.",
                    }
                )
            else:
                deactivated.append(
                    {"employee_id": record_.employee_id, "name": record_.display_name}
                )
        await session.flush()

        # Department edits that are no longer among this source's departments.
        _, choices = await source_departments(session, tenant_id, feed.id)
        allowed = {value.casefold() for value in choices}
        department_review = [
            {
                "employee_id": record_.employee_id,
                "name": record_.display_name,
                "department": record_.department_override,
            }
            for record_ in records
            if record_.source_id == feed.id
            and record_.status == "active"
            and record_.department_override
            and record_.department_override.casefold() not in allowed
        ]

        # Department heads who left or moved are flagged for an admin on Approvals.
        heads_flagged = await check_department_heads(session, tenant_id)
        reroutes = await reroute_open_approvals(session, tenant_id, settings, now)
        unresolved = unresolved_references(records)

        approver_ids = {
            value
            for record_ in directory.values()
            if record_.status == "active"
            for value in (record_.manager_employee_id, record_.hod_employee_id)
            if value
        }
        summary.update(
            {
                "awaiting_verification": len(awaiting),
                "deactivated": len(deactivated),
                "needs_review": len(review) + len(email_changes) + len(department_review),
                "rerouted": len(reroutes),
                "department_heads_flagged": heads_flagged,
                "department_replaced": len(department_replaced),
                "unresolved": len(unresolved),
                "sites_added": len(org_changes.sites_added),
                "departments_added": len(org_changes.departments_added),
                "records_filled": records_filled,
            }
        )
        report.update(
            {
                "awaiting": [
                    {
                        "employee_id": record_.employee_id,
                        "name": record_.display_name,
                        "reason": "approver" if record_.employee_id in approver_ids else "employee",
                    }
                    for record_ in awaiting[:REPORT_LIST_LIMIT]
                ],
                "deactivated": deactivated[:REPORT_LIST_LIMIT],
                "review": review[:REPORT_LIST_LIMIT],
                "email_changes": email_changes[:REPORT_LIST_LIMIT],
                "department_replaced": department_replaced[:REPORT_LIST_LIMIT],
                "department_review": department_review[:REPORT_LIST_LIMIT],
                "unresolved": unresolved[:REPORT_LIST_LIMIT],
                "reroutes": reroutes[:REPORT_LIST_LIMIT],
                "org": org_changes.as_dict(),
            }
        )
        if force:
            report["forced"] = True
        run = record("applied", summary, report)
        await session.flush()
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor.user.id if actor else None,
            subject_user_id=None,
            event_type="directory.sync_applied",
            entity_type="directory_run",
            entity_id=run.id,
            entity_reference=file_name[:100],
            summary=(
                f"HR directory ({feed.name}) updated from {file_name}: {len(plan.new)} new, "
                f"{len(plan.changed)} changed, {len(plan.leaving)} left, "
                f"{len(awaiting)} awaiting verification, {len(deactivated)} deactivated."
            ),
            details={
                "source_id": str(feed.id),
                **{key: value for key, value in summary.items() if key != "file_mtime"},
            },
        )
        return _summary(run)


def inbox_folder(settings: Settings, tenant_slug: str, source_slug: str = PRIMARY_SLUG) -> Path:
    """Where files for a source are dropped. The primary source uses the workspace folder."""
    base = Path(settings.hr_directory_inbox_dir) / tenant_slug
    return base if source_slug == PRIMARY_SLUG else base / source_slug


def waiting_files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(
        (
            path
            for path in folder.iterdir()
            if path.is_file()
            and path.suffix.casefold() in (".xlsx", ".csv")
            and not path.name.startswith((".", "~$"))
        ),
        key=lambda path: path.stat().st_mtime,
    )


async def _source_slugs(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID | None
) -> list[tuple[uuid.UUID, str, int]]:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        if source_id is None:
            await get_source(session, tenant_id, None)  # makes sure the primary exists
        statement = select(
            DirectorySource.id, DirectorySource.slug, DirectorySource.retention_days
        ).where(DirectorySource.tenant_id == tenant_id)
        if source_id is not None:
            statement = statement.where(DirectorySource.id == source_id)
        rows = (await session.execute(statement.order_by(DirectorySource.created_at))).all()
        if source_id is not None and not rows:
            raise SourceNotFoundError
        return [(row[0], row[1], int(row[2])) for row in rows]


async def process_inbox(
    *,
    tenant_id: uuid.UUID,
    tenant_slug: str,
    actor: SessionIdentity | None,
    settings: Settings,
    session: AsyncSession,
    source_id: uuid.UUID | None = None,
) -> list[DirectoryRunSummary]:
    """Apply every settled file in each source's inbox folder (or one source's), oldest first."""
    results: list[DirectoryRunSummary] = []
    for feed_id, slug, _ in await _source_slugs(session, tenant_id, source_id):
        folder = inbox_folder(settings, tenant_slug, slug)
        now = datetime.now(UTC).timestamp()
        for path in waiting_files(folder):
            mtime = path.stat().st_mtime
            if now - mtime < SETTLE_SECONDS:
                continue
            result = await run_directory_sync(
                tenant_id=tenant_id,
                content=path.read_bytes(),
                file_name=path.name,
                source="inbox",
                actor=actor,
                settings=settings,
                session=session,
                apply=True,
                file_mtime=mtime,
                source_id=feed_id,
            )
            destination = folder / (
                "processed" if result.status in ("applied", "duplicate") else "rejected"
            )
            destination.mkdir(exist_ok=True)
            stamped = destination / f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{path.name}"
            shutil.move(str(path), stamped)
            os.chmod(stamped, 0o600)
            results.append(result)
    return results


async def purge_old_copies(
    *, tenant_id: uuid.UUID, tenant_slug: str, settings: Settings, session: AsyncSession
) -> int:
    """Delete processed and rejected copies older than each source's retention period."""
    removed = 0
    now = datetime.now(UTC).timestamp()
    for _, slug, retention_days in await _source_slugs(session, tenant_id, None):
        folder = inbox_folder(settings, tenant_slug, slug)
        for kept in ("processed", "rejected"):
            directory = folder / kept
            if not directory.is_dir():
                continue
            for path in directory.iterdir():
                if path.is_file() and now - path.stat().st_mtime > retention_days * 86400:
                    path.unlink(missing_ok=True)
                    removed += 1
    return removed
