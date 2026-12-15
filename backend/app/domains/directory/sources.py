"""Directory sources: add and edit HR feeds, map their columns, and manage departments."""

import re
import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.directory.controllers import source_view
from app.domains.directory.models import (
    DirectoryEmployee,
    DirectorySource,
    DirectorySourceDepartment,
)
from app.domains.directory.parser import (
    FIELD_LABELS,
    HEADER_ALIASES,
    REQUIRED_FIELDS,
    ReportFormatError,
    header_fingerprint,
    read_headers,
    suggest_mapping,
    validate_mapping,
)
from app.domains.directory.schemas import (
    DepartmentChoices,
    DirectoryEmployeeSummary,
    DirectorySourceView,
    MappingCommand,
    MappingField,
    MappingPreview,
    SourceCommand,
)
from app.domains.directory.sync import (
    RESERVED_SLUGS,
    SourceNotFoundError,
    get_source,
    source_departments,
)
from app.domains.identity.schemas import SessionIdentity

MAX_SOURCES = 20


class SourceConflictError(Exception):
    pass


class EmployeeNotFoundError(Exception):
    pass


def _slug(name: str, taken: set[str]) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-")[:50] or "source"
    if base in RESERVED_SLUGS:
        base = f"{base}-source"
    slug, number = base, 2
    while slug in taken:
        slug = f"{base}-{number}"
        number += 1
    return slug


async def _sources(session: AsyncSession, tenant_id: uuid.UUID) -> list[DirectorySource]:
    return list(
        (
            await session.scalars(
                select(DirectorySource).where(DirectorySource.tenant_id == tenant_id)
            )
        ).all()
    )


def _audit(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    actor: SessionIdentity,
    event_type: str,
    source: DirectorySource,
    summary: str,
    details: dict[str, object] | None = None,
) -> None:
    record_audit_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor.user.id,
        subject_user_id=actor.user.id,
        event_type=event_type,
        entity_type="directory_source",
        entity_id=source.id,
        entity_reference=source.name[:100],
        summary=summary,
        details=details or {},
    )


async def create_source(
    tenant_id: uuid.UUID,
    tenant_slug: str,
    actor: SessionIdentity,
    command: SourceCommand,
    settings: Settings,
    session: AsyncSession,
) -> DirectorySourceView:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await get_source(session, tenant_id, None)  # the primary exists before any other
        sources = await _sources(session, tenant_id)
        if len(sources) >= MAX_SOURCES:
            raise SourceConflictError(f"A workspace can have at most {MAX_SOURCES} HR sources.")
        if any(source.name.casefold() == command.name.casefold() for source in sources):
            raise SourceConflictError("Another HR source already has that name.")
        source = DirectorySource(
            tenant_id=tenant_id,
            name=command.name,
            slug=_slug(command.name, {source.slug for source in sources}),
            is_primary=False,
            allowed_email_domains=command.allowed_email_domains,
            max_drop_percent=command.max_drop_percent,
            retention_days=command.retention_days,
            file_name_pattern=command.file_name_pattern,
            file_name_match=command.file_name_match,
        )
        session.add(source)
        await session.flush()
        _audit(
            session,
            tenant_id,
            actor,
            "directory.source_created",
            source,
            f"Added the HR source {source.name}.",
            command.model_dump(),
        )
        return source_view(source, settings, tenant_slug)


async def update_source(
    tenant_id: uuid.UUID,
    tenant_slug: str,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    command: SourceCommand,
    settings: Settings,
    session: AsyncSession,
) -> DirectorySourceView:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        others = [item for item in await _sources(session, tenant_id) if item.id != source.id]
        if any(item.name.casefold() == command.name.casefold() for item in others):
            raise SourceConflictError("Another HR source already has that name.")
        before = {
            "name": source.name,
            "allowed_email_domains": list(source.allowed_email_domains or []),
            "max_drop_percent": source.max_drop_percent,
            "retention_days": source.retention_days,
            "file_name_pattern": source.file_name_pattern,
            "file_name_match": source.file_name_match,
        }
        source.name = command.name
        source.file_name_pattern = command.file_name_pattern
        source.file_name_match = command.file_name_match
        source.allowed_email_domains = command.allowed_email_domains
        source.max_drop_percent = command.max_drop_percent
        source.retention_days = command.retention_days
        _audit(
            session,
            tenant_id,
            actor,
            "directory.source_updated",
            source,
            f"Updated the HR source {source.name}.",
            {"before": before, "after": command.model_dump()},
        )
        return source_view(source, settings, tenant_slug)


async def make_primary(
    tenant_id: uuid.UUID,
    tenant_slug: str,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    settings: Settings,
    session: AsyncSession,
) -> DirectorySourceView:
    """The primary source wins when two sources report the same email."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        if source.is_primary:
            return source_view(source, settings, tenant_slug)
        previous = await get_source(session, tenant_id, None, lock=True)
        # Only the flag moves; each source keeps its own inbox folder.
        previous.is_primary = False
        await session.flush()
        source.is_primary = True
        await session.flush()
        _audit(
            session,
            tenant_id,
            actor,
            "directory.source_made_primary",
            source,
            f"Made {source.name} the primary HR source (was {previous.name}).",
            {"previous_source_id": str(previous.id)},
        )
        return source_view(source, settings, tenant_slug)


async def delete_source(
    tenant_id: uuid.UUID, source_id: uuid.UUID, actor: SessionIdentity, session: AsyncSession
) -> None:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        if source.is_primary:
            raise SourceConflictError("The primary HR source cannot be removed.")
        employees = await session.scalar(
            select(func.count()).where(
                DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.source_id == source.id
            )
        )
        if employees:
            raise SourceConflictError(
                f"{source.name} still has {employees} employee(s). A source can only be removed "
                "before any of its files is applied."
            )
        _audit(
            session,
            tenant_id,
            actor,
            "directory.source_deleted",
            source,
            f"Removed the HR source {source.name}.",
        )
        await session.delete(source)


# Column mapping ----------------------------------------------------------------------------


def _fields() -> list[MappingField]:
    return [
        MappingField(key=key, label=FIELD_LABELS[key], required=key in REQUIRED_FIELDS)
        for key in HEADER_ALIASES
    ]


async def preview_mapping(
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    content: bytes,
    file_name: str,
    session: AsyncSession,
) -> MappingPreview:
    """Read a sample file's columns and suggest which column feeds each field."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id)
        current = source.column_mapping
    headers, rows = read_headers(content, file_name)
    named = [header for header in headers if header]
    if not named:
        raise ReportFormatError("The first row of the file has no column names.")
    return MappingPreview(
        headers=named,
        rows=rows,
        suggested=suggest_mapping(named),
        current=current,
        fields=_fields(),
    )


async def save_mapping(
    tenant_id: uuid.UUID,
    tenant_slug: str,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    command: MappingCommand,
    settings: Settings,
    session: AsyncSession,
) -> DirectorySourceView:
    headers = [header for header in command.headers if header]
    mapping = validate_mapping(command.mapping, headers)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        before = source.column_mapping
        source.column_mapping = mapping
        source.header_fingerprint = header_fingerprint(headers)
        _audit(
            session,
            tenant_id,
            actor,
            "directory.mapping_saved",
            source,
            f"Saved the column mapping for {source.name}.",
            {"before": before, "after": mapping},
        )
        return source_view(source, settings, tenant_slug)


# Departments -------------------------------------------------------------------------------


async def get_department_choices(
    tenant_id: uuid.UUID, source_id: uuid.UUID, session: AsyncSession
) -> DepartmentChoices:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await get_source(session, tenant_id, source_id)
        return await _choices(session, tenant_id, source_id)


async def get_employee_department_choices(
    tenant_id: uuid.UUID, employee_id: str, session: AsyncSession
) -> DepartmentChoices:
    """The departments one employee can be given: those of their own source."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source_id = await session.scalar(
            select(DirectoryEmployee.source_id).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.employee_id == employee_id.strip().upper(),
            )
        )
        if source_id is None:
            raise EmployeeNotFoundError
        return await _choices(session, tenant_id, source_id)


async def _choices(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> DepartmentChoices:
    origin, choices = await source_departments(session, tenant_id, source_id)
    added = (
        await session.scalars(
            select(DirectorySourceDepartment.name).where(
                DirectorySourceDepartment.tenant_id == tenant_id,
                DirectorySourceDepartment.source_id == source_id,
            )
        )
    ).all()
    return DepartmentChoices(origin=origin, choices=choices, added=sorted(added, key=str.casefold))


async def _require_admin_list(
    session: AsyncSession, tenant_id: uuid.UUID, source: DirectorySource
) -> None:
    origin, _ = await source_departments(session, tenant_id, source.id)
    if origin == "hr":
        raise SourceConflictError(
            f"{source.name}'s HR file has departments, so only those can be used."
        )


async def _department(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID, name: str
) -> DirectorySourceDepartment | None:
    return await session.scalar(
        select(DirectorySourceDepartment).where(
            DirectorySourceDepartment.tenant_id == tenant_id,
            DirectorySourceDepartment.source_id == source_id,
            func.lower(DirectorySourceDepartment.name) == name.casefold(),
        )
    )


async def _people_in(
    session: AsyncSession, tenant_id: uuid.UUID, source_id: uuid.UUID, name: str
) -> int:
    return int(
        await session.scalar(
            select(func.count()).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.source_id == source_id,
                func.lower(DirectoryEmployee.department_override) == name.casefold(),
            )
        )
        or 0
    )


async def add_department(
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    name: str,
    session: AsyncSession,
) -> DepartmentChoices:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        await _require_admin_list(session, tenant_id, source)
        if await _department(session, tenant_id, source.id, name):
            raise SourceConflictError(f"{name} is already in {source.name}'s departments.")
        session.add(
            DirectorySourceDepartment(
                tenant_id=tenant_id,
                source_id=source.id,
                name=name,
                created_by_user_id=actor.user.id,
            )
        )
        _audit(
            session,
            tenant_id,
            actor,
            "directory.department_added",
            source,
            f"Added the department {name} to {source.name}.",
            {"name": name},
        )
        await session.flush()
        return await _choices(session, tenant_id, source.id)


async def rename_department(
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    previous: str,
    name: str,
    session: AsyncSession,
) -> DepartmentChoices:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        await _require_admin_list(session, tenant_id, source)
        department = await _department(session, tenant_id, source.id, previous)
        if department is None:
            raise SourceConflictError(f"{previous} is not one of {source.name}'s departments.")
        clash = await _department(session, tenant_id, source.id, name)
        if clash is not None and clash.id != department.id:
            raise SourceConflictError(f"{name} is already in {source.name}'s departments.")
        old_name = department.name
        department.name = name
        # People given the old name follow the rename.
        await session.execute(
            update(DirectoryEmployee)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.source_id == source.id,
                func.lower(DirectoryEmployee.department_override) == old_name.casefold(),
            )
            .values(department_override=name)
        )
        _audit(
            session,
            tenant_id,
            actor,
            "directory.department_renamed",
            source,
            f"Renamed the department {old_name} to {name} in {source.name}.",
            {"from": old_name, "to": name},
        )
        await session.flush()
        return await _choices(session, tenant_id, source.id)


async def remove_department(
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    actor: SessionIdentity,
    name: str,
    session: AsyncSession,
) -> DepartmentChoices:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        source = await get_source(session, tenant_id, source_id, lock=True)
        department = await _department(session, tenant_id, source.id, name)
        if department is None:
            raise SourceConflictError(f"{name} is not one of {source.name}'s departments.")
        people = await _people_in(session, tenant_id, source.id, department.name)
        if people:
            raise SourceConflictError(
                f"{people} employee(s) are in {department.name}. Move them to another "
                "department first."
            )
        _audit(
            session,
            tenant_id,
            actor,
            "directory.department_removed",
            source,
            f"Removed the department {department.name} from {source.name}.",
            {"name": department.name},
        )
        await session.delete(department)
        await session.flush()
        return await _choices(session, tenant_id, source.id)


async def set_employee_department(
    tenant_id: uuid.UUID,
    employee_id: str,
    actor: SessionIdentity,
    department: str | None,
    session: AsyncSession,
) -> DirectoryEmployeeSummary:
    """An administrator's department edit, chosen from the employee's source only."""
    from app.domains.directory.controllers import _approver_ids, employee_summary

    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        record = await session.scalar(
            select(DirectoryEmployee)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.employee_id == employee_id.strip().upper(),
            )
            .with_for_update()
        )
        if record is None:
            raise EmployeeNotFoundError
        source = await get_source(session, tenant_id, record.source_id)
        before = record.department_override
        value = " ".join((department or "").split()) or None
        if value is not None:
            _, choices = await source_departments(session, tenant_id, source.id)
            chosen = next((item for item in choices if item.casefold() == value.casefold()), None)
            if chosen is None:
                raise SourceConflictError(
                    f"{value} is not one of {source.name}'s departments."
                    if choices
                    else f"{source.name} has no departments yet. Add them on the source first."
                )
            # Choosing the HR department itself is the same as having no edit.
            value = None if chosen == record.department else chosen
        record.department_override = value
        record.department_override_by_user_id = actor.user.id if value else None
        record.department_override_at = datetime.now(UTC) if value else None
        if before != value:
            record_audit_event(
                session,
                tenant_id=tenant_id,
                actor_user_id=actor.user.id,
                subject_user_id=record.user_id,
                event_type="directory.department_changed",
                entity_type="directory_employee",
                entity_id=record.id,
                entity_reference=record.employee_id,
                summary=(
                    f"Changed {record.display_name}'s department to {value or record.department}"
                    f" (HR: {record.department or 'none'})."
                ),
                details={"from": before, "to": value, "hr_department": record.department},
            )
        await session.flush()
        if before != value:
            from app.domains.directory.org_sync import apply_hr_profiles

            await apply_hr_profiles(session, tenant_id)
        manager_name = await session.scalar(
            select(DirectoryEmployee.display_name).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.employee_id == record.manager_employee_id,
            )
        )
        hod_name = await session.scalar(
            select(DirectoryEmployee.display_name).where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.employee_id == record.hod_employee_id,
            )
        )
        return employee_summary(
            record,
            manager_name,
            hod_name,
            source.name,
            await _approver_ids(session, tenant_id),
        )


__all__ = [
    "EmployeeNotFoundError",
    "SourceConflictError",
    "SourceNotFoundError",
    "add_department",
    "create_source",
    "delete_source",
    "get_department_choices",
    "get_employee_department_choices",
    "make_primary",
    "preview_mapping",
    "remove_department",
    "rename_department",
    "save_mapping",
    "set_employee_department",
    "update_source",
]
