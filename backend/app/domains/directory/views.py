import uuid
from collections.abc import Awaitable
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.domains.directory.controllers import (
    exclude_employees,
    get_overview,
    list_runs,
    search_employees,
    verify_employees,
)
from app.domains.directory.parser import MAX_FILE_BYTES, ReportFormatError
from app.domains.directory.schemas import (
    DepartmentChoices,
    DepartmentNameCommand,
    DepartmentRenameCommand,
    DirectoryEmployeeSummary,
    DirectoryOverview,
    DirectoryRunSummary,
    DirectorySourceView,
    EmployeeDepartmentCommand,
    ExcludeEmployeesCommand,
    MappingCommand,
    MappingPreview,
    SftpActionResult,
    SftpSourceCommand,
    SftpSourceView,
    SourceCommand,
    TrustHostKeyCommand,
    VerifyEmployeesCommand,
    VerifyEmployeesResult,
)
from app.domains.directory.sftp_controllers import (
    SftpNotConfiguredError,
    check_server_key,
    fetch_and_apply,
    get_sftp_source,
    save_sftp_source,
    test_sftp_source,
    trust_server_key,
)
from app.domains.directory.sources import (
    EmployeeNotFoundError,
    SourceConflictError,
    add_department,
    create_source,
    delete_source,
    get_department_choices,
    get_employee_department_choices,
    make_primary,
    preview_mapping,
    remove_department,
    rename_department,
    save_mapping,
    set_employee_department,
    update_source,
)
from app.domains.directory.sync import SourceNotFoundError, process_inbox, run_directory_sync
from app.domains.identity.dependencies import (
    SessionDependency,
    SettingsDependency,
    TenantAdminIdentity,
    TenantDependency,
    WorkspaceOwnerIdentity,
)

router = APIRouter(prefix="/admin/directory", tags=["hr directory"])

SourceQuery = Annotated[uuid.UUID | None, Query()]


async def _guard[Result](call: Awaitable[Result]) -> Result:
    """Turn directory errors into HTTP responses."""
    try:
        return await call
    except SourceNotFoundError as error:
        raise HTTPException(status_code=404, detail="That HR source was not found.") from error
    except EmployeeNotFoundError as error:
        raise HTTPException(
            status_code=404, detail="That employee is not in the HR directory."
        ) from error
    except SourceConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except (ReportFormatError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.get("", response_model=DirectoryOverview)
async def get_directory_overview(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> DirectoryOverview:
    return await get_overview(tenant.tenant_id, tenant.slug, settings, session)


@router.get("/runs", response_model=list[DirectoryRunSummary])
async def get_directory_runs(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> list[DirectoryRunSummary]:
    return await list_runs(tenant.tenant_id, session, source_id)


@router.get("/employees", response_model=list[DirectoryEmployeeSummary])
async def get_directory_employees(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    query: Annotated[str, Query(max_length=120)] = "",
    review: Annotated[str | None, Query(pattern="^(pending|approved|excluded)$")] = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 50,
    source_id: SourceQuery = None,
) -> list[DirectoryEmployeeSummary]:
    return await search_employees(
        tenant.tenant_id, query, session, limit=limit, review=review, source_id=source_id
    )


@router.get("/employees/{employee_id}/departments", response_model=DepartmentChoices)
async def get_employee_departments(
    employee_id: str,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentChoices:
    return await _guard(get_employee_department_choices(tenant.tenant_id, employee_id, session))


@router.put("/employees/{employee_id}/department", response_model=DirectoryEmployeeSummary)
async def put_employee_department(
    employee_id: str,
    command: EmployeeDepartmentCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DirectoryEmployeeSummary:
    """Change an employee's department, chosen from their own source's departments."""
    return await _guard(
        set_employee_department(
            tenant.tenant_id, employee_id, identity, command.department, session
        )
    )


@router.post("/employees/verify", response_model=VerifyEmployeesResult)
async def post_verify_employees(
    command: VerifyEmployeesCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> VerifyEmployeesResult:
    """Verify imported employees and send their invitations."""
    return await verify_employees(
        tenant_id=tenant.tenant_id,
        employee_ids=command.employee_ids,
        role_key=command.role_key,
        actor=identity,
        settings=settings,
        session=session,
    )


@router.post("/employees/exclude", response_model=dict[str, int])
async def post_exclude_employees(
    command: ExcludeEmployeesCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> dict[str, int]:
    excluded = await exclude_employees(
        tenant_id=tenant.tenant_id,
        employee_ids=command.employee_ids,
        actor=identity,
        session=session,
    )
    return {"excluded": excluded}


@router.post("/upload", response_model=DirectoryRunSummary)
async def upload_directory_file(
    request: Request,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    file_name: Annotated[str, Query(min_length=5, max_length=200)],
    mode: Annotated[str, Query(pattern="^(preview|apply)$")] = "preview",
    force: bool = False,
    source_id: SourceQuery = None,
) -> DirectoryRunSummary:
    """Upload the HR report as the raw request body (preview first, then apply)."""
    content = await request.body()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 10 MB.")
    return await _guard(
        run_directory_sync(
            tenant_id=tenant.tenant_id,
            content=content,
            file_name=file_name,
            source="upload",
            actor=identity,
            settings=settings,
            session=session,
            apply=mode == "apply",
            force=force,
            source_id=source_id,
        )
    )


@router.post("/inbox/process", response_model=list[DirectoryRunSummary])
async def process_directory_inbox(
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> list[DirectoryRunSummary]:
    return await _guard(
        process_inbox(
            tenant_id=tenant.tenant_id,
            tenant_slug=tenant.slug,
            actor=identity,
            settings=settings,
            session=session,
            source_id=source_id,
        )
    )


NOT_CONFIGURED = "Save the SFTP server address first."


@router.get("/sftp", response_model=SftpSourceView)
async def get_directory_sftp(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpSourceView:
    return await _guard(get_sftp_source(tenant.tenant_id, session, source_id))


@router.put("/sftp", response_model=SftpSourceView)
async def put_directory_sftp(
    command: SftpSourceCommand,
    identity: WorkspaceOwnerIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpSourceView:
    return await _guard(
        save_sftp_source(tenant.tenant_id, identity, command, settings, session, source_id)
    )


@router.post("/sftp/check-key", response_model=SftpActionResult)
async def post_directory_sftp_check_key(
    _: WorkspaceOwnerIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpActionResult:
    try:
        return await check_server_key(tenant.tenant_id, settings, session, source_id)
    except SftpNotConfiguredError as error:
        raise HTTPException(status_code=409, detail=NOT_CONFIGURED) from error


@router.post("/sftp/trust-key", response_model=SftpSourceView)
async def post_directory_sftp_trust_key(
    command: TrustHostKeyCommand,
    identity: WorkspaceOwnerIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpSourceView:
    try:
        return await trust_server_key(
            tenant.tenant_id, identity, command.fingerprint, session, source_id
        )
    except SftpNotConfiguredError as error:
        raise HTTPException(
            status_code=409,
            detail="That fingerprint is not the one the server presented. Check the server again.",
        ) from error


@router.post("/sftp/test", response_model=SftpActionResult)
async def post_directory_sftp_test(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpActionResult:
    try:
        return await test_sftp_source(tenant.tenant_id, settings, session, source_id)
    except SftpNotConfiguredError as error:
        raise HTTPException(status_code=409, detail=NOT_CONFIGURED) from error


@router.post("/sftp/fetch", response_model=SftpActionResult)
async def post_directory_sftp_fetch(
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
    source_id: SourceQuery = None,
) -> SftpActionResult:
    """Ad-hoc run: fetch the newest report now and apply it."""
    try:
        return await fetch_and_apply(
            tenant_id=tenant.tenant_id,
            tenant_slug=tenant.slug,
            actor=identity,
            settings=settings,
            session=session,
            source_id=source_id,
        )
    except SftpNotConfiguredError as error:
        raise HTTPException(status_code=409, detail=NOT_CONFIGURED) from error


# Sources ---------------------------------------------------------------------------------------


@router.post("/sources", response_model=DirectorySourceView, status_code=201)
async def post_directory_source(
    command: SourceCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> DirectorySourceView:
    return await _guard(
        create_source(tenant.tenant_id, tenant.slug, identity, command, settings, session)
    )


@router.put("/sources/{source_id}", response_model=DirectorySourceView)
async def put_directory_source(
    source_id: uuid.UUID,
    command: SourceCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> DirectorySourceView:
    return await _guard(
        update_source(
            tenant.tenant_id, tenant.slug, source_id, identity, command, settings, session
        )
    )


@router.post("/sources/{source_id}/primary", response_model=DirectorySourceView)
async def post_directory_source_primary(
    source_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> DirectorySourceView:
    return await _guard(
        make_primary(tenant.tenant_id, tenant.slug, source_id, identity, settings, session)
    )


@router.delete("/sources/{source_id}", status_code=204)
async def delete_directory_source(
    source_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> Response:
    await _guard(delete_source(tenant.tenant_id, source_id, identity, session))
    return Response(status_code=204)


@router.post("/sources/{source_id}/mapping/preview", response_model=MappingPreview)
async def post_directory_mapping_preview(
    source_id: uuid.UUID,
    request: Request,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    file_name: Annotated[str, Query(min_length=5, max_length=200)],
) -> MappingPreview:
    """Upload a sample file as the raw request body to read its columns."""
    content = await request.body()
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 10 MB.")
    return await _guard(preview_mapping(tenant.tenant_id, source_id, content, file_name, session))


@router.put("/sources/{source_id}/mapping", response_model=DirectorySourceView)
async def put_directory_mapping(
    source_id: uuid.UUID,
    command: MappingCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> DirectorySourceView:
    return await _guard(
        save_mapping(tenant.tenant_id, tenant.slug, source_id, identity, command, settings, session)
    )


@router.get("/sources/{source_id}/departments", response_model=DepartmentChoices)
async def get_directory_departments(
    source_id: uuid.UUID,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentChoices:
    return await _guard(get_department_choices(tenant.tenant_id, source_id, session))


@router.post("/sources/{source_id}/departments", response_model=DepartmentChoices)
async def post_directory_department(
    source_id: uuid.UUID,
    command: DepartmentNameCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentChoices:
    """Add a department to a source whose HR file has none."""
    return await _guard(
        add_department(tenant.tenant_id, source_id, identity, command.name, session)
    )


@router.patch("/sources/{source_id}/departments", response_model=DepartmentChoices)
async def patch_directory_department(
    source_id: uuid.UUID,
    command: DepartmentRenameCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentChoices:
    return await _guard(
        rename_department(
            tenant.tenant_id, source_id, identity, command.previous, command.name, session
        )
    )


@router.delete("/sources/{source_id}/departments", response_model=DepartmentChoices)
async def delete_directory_department(
    source_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    name: Annotated[str, Query(min_length=1, max_length=200)],
) -> DepartmentChoices:
    return await _guard(remove_department(tenant.tenant_id, source_id, identity, name, session))
