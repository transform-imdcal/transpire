import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError

from app.domains.configuration.controllers import (
    ConfigurationConflictError,
    ConfigurationNotFoundError,
    create_item,
    create_workflow_version,
    discard_workflow_version,
    list_approver_groups,
    list_items,
    list_workflow_assignees,
    list_workflows,
    preview_workflow,
    publish_workflow_version,
    save_approver_group,
    update_item,
    update_workflow_version,
)
from app.domains.configuration.department_heads import (
    DepartmentHeadError,
    DepartmentHeadRuleCommand,
    DepartmentHeadsOverview,
    HeadSuggestion,
    ImportResult,
    acknowledge_department_head_rule,
    delete_department_head_rule,
    department_heads_overview,
    export_department_heads,
    import_department_heads,
    save_department_head_rule,
    suggest_department_heads,
)
from app.domains.configuration.schemas import (
    ApproverGroupCommand,
    ApproverGroupSummary,
    ConfigurationItemCreate,
    ConfigurationItemSummary,
    ConfigurationItemUpdate,
    ConfigurationKind,
    SiteGroupCommand,
    SiteGroupResult,
    WorkflowAssigneeSummary,
    WorkflowPreviewCommand,
    WorkflowPreviewResult,
    WorkflowSummary,
    WorkflowVersionCreate,
    WorkflowVersionSummary,
    WorkflowVersionUpdate,
)
from app.domains.configuration.site_groups import (
    SiteGroupError,
    SiteNotFoundError,
    group_sites,
)
from app.domains.identity.dependencies import (
    SessionDependency,
    TenantAdminIdentity,
    TenantDependency,
)

router = APIRouter(prefix="/admin/configuration", tags=["tenant configuration"])


@router.get("/master-data/{kind}", response_model=list[ConfigurationItemSummary])
async def get_configuration_items(
    kind: ConfigurationKind,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> list[ConfigurationItemSummary]:
    return await list_items(tenant.tenant_id, kind, session)


@router.post(
    "/master-data/{kind}",
    response_model=ConfigurationItemSummary,
    status_code=status.HTTP_201_CREATED,
)
async def post_configuration_item(
    kind: ConfigurationKind,
    command: ConfigurationItemCreate,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> ConfigurationItemSummary:
    try:
        return await create_item(tenant.tenant_id, kind, command, session)
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="That code is already in use for this configuration type."
        ) from error


@router.patch("/master-data/{kind}/{item_id}", response_model=ConfigurationItemSummary)
async def patch_configuration_item(
    kind: ConfigurationKind,
    item_id: uuid.UUID,
    command: ConfigurationItemUpdate,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> ConfigurationItemSummary:
    try:
        return await update_item(
            tenant.tenant_id, kind, item_id, command, session, identity.user.id
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Configuration item not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="That code is already in use for this configuration type."
        ) from error


@router.post("/master-data/site/{site_id}/group", response_model=SiteGroupResult)
async def post_site_group(
    site_id: uuid.UUID,
    command: SiteGroupCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    mode: Annotated[str, Query(pattern="^(preview|apply)$")] = "preview",
) -> SiteGroupResult:
    """Fold other sites into this one: preview what moves, then apply."""
    try:
        return await group_sites(
            tenant_id=tenant.tenant_id,
            target_id=site_id,
            site_ids=command.site_ids,
            actor=identity,
            apply=mode == "apply",
            session=session,
        )
    except SiteNotFoundError as error:
        raise HTTPException(status_code=404, detail="Site not found.") from error
    except SiteGroupError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/workflows/contracts", response_model=list[WorkflowSummary])
async def get_workflow_contracts(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> list[WorkflowSummary]:
    return await list_workflows(tenant.tenant_id, session)


@router.get("/workflows/assignees", response_model=list[WorkflowAssigneeSummary])
async def get_workflow_assignees(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    query: Annotated[str | None, Query(max_length=120)] = None,
) -> list[WorkflowAssigneeSummary]:
    """All approvers, or with ``query`` (2+ characters) the first 20 name or email matches."""
    return await list_workflow_assignees(tenant.tenant_id, session, query)


@router.post(
    "/workflows/{workflow_id}/versions", response_model=WorkflowVersionSummary, status_code=201
)
async def post_workflow_version(
    workflow_id: uuid.UUID,
    command: WorkflowVersionCreate,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> WorkflowVersionSummary:
    try:
        return await create_workflow_version(
            tenant.tenant_id, identity.user.id, workflow_id, command, session
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Workflow not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.put("/workflows/{workflow_id}/versions/{version_id}", response_model=WorkflowVersionSummary)
async def put_workflow_version(
    workflow_id: uuid.UUID,
    version_id: uuid.UUID,
    command: WorkflowVersionUpdate,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> WorkflowVersionSummary:
    try:
        return await update_workflow_version(
            tenant.tenant_id, identity.user.id, workflow_id, version_id, command, session
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Workflow version not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete("/workflows/{workflow_id}/versions/{version_id}", status_code=204)
async def delete_workflow_version(
    workflow_id: uuid.UUID,
    version_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> Response:
    try:
        await discard_workflow_version(
            tenant.tenant_id, identity.user.id, workflow_id, version_id, session
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Workflow version not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(status_code=204)


@router.post("/workflows/{workflow_id}/versions/{version_id}/publish", status_code=204)
async def publish_workflow(
    workflow_id: uuid.UUID,
    version_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> Response:
    try:
        await publish_workflow_version(
            tenant.tenant_id, identity.user.id, workflow_id, version_id, session
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Workflow version not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return Response(status_code=204)


@router.get("/approver-groups", response_model=list[ApproverGroupSummary])
async def get_approver_groups(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> list[ApproverGroupSummary]:
    return await list_approver_groups(tenant.tenant_id, session)


@router.post("/approver-groups", response_model=ApproverGroupSummary, status_code=201)
async def post_approver_group(
    command: ApproverGroupCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> ApproverGroupSummary:
    try:
        return await save_approver_group(tenant.tenant_id, identity.user.id, None, command, session)
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="An approver group with this name already exists."
        ) from error


@router.put("/approver-groups/{group_id}", response_model=ApproverGroupSummary)
async def put_approver_group(
    group_id: uuid.UUID,
    command: ApproverGroupCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> ApproverGroupSummary:
    try:
        return await save_approver_group(
            tenant.tenant_id, identity.user.id, group_id, command, session
        )
    except ConfigurationNotFoundError as error:
        raise HTTPException(status_code=404, detail="Approver group not found.") from error
    except ConfigurationConflictError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except IntegrityError as error:
        raise HTTPException(
            status_code=409, detail="An approver group with this name already exists."
        ) from error


@router.post("/workflows/preview", response_model=WorkflowPreviewResult)
async def post_workflow_preview(
    command: WorkflowPreviewCommand,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> WorkflowPreviewResult:
    try:
        return await preview_workflow(tenant.tenant_id, command, session)
    except ConfigurationNotFoundError as error:
        raise HTTPException(
            status_code=404, detail="That employee ID is not in the HR directory."
        ) from error


# --- Department heads ----------------------------------------------------------------------


async def _heads_guard(call):  # type: ignore[no-untyped-def]
    try:
        return await call
    except DepartmentHeadError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/department-heads", response_model=DepartmentHeadsOverview)
async def get_department_heads(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> DepartmentHeadsOverview:
    return await department_heads_overview(tenant.tenant_id, session)


@router.put("/department-heads", response_model=DepartmentHeadsOverview)
async def put_department_head(
    command: DepartmentHeadRuleCommand,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentHeadsOverview:
    """Set the head of a department for a site, a country or the whole group."""
    return await _heads_guard(
        save_department_head_rule(tenant.tenant_id, identity.user.id, command, session)
    )


@router.delete("/department-heads/{rule_id}", response_model=DepartmentHeadsOverview)
async def remove_department_head(
    rule_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentHeadsOverview:
    return await _heads_guard(
        delete_department_head_rule(tenant.tenant_id, identity.user.id, rule_id, session)
    )


@router.post("/department-heads/{rule_id}/confirm", response_model=DepartmentHeadsOverview)
async def confirm_department_head(
    rule_id: uuid.UUID,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> DepartmentHeadsOverview:
    """Keep a flagged head: the HR change is intended (e.g. they sit in Group IT)."""
    return await _heads_guard(
        acknowledge_department_head_rule(tenant.tenant_id, identity.user.id, rule_id, session)
    )


@router.get("/department-heads/suggestions", response_model=list[HeadSuggestion])
async def get_department_head_suggestions(
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
    department_id: uuid.UUID,
    scope: Annotated[str, Query(pattern="^(site|country|group)$")],
    site_id: uuid.UUID | None = None,
    country: Annotated[str | None, Query(max_length=80)] = None,
) -> list[HeadSuggestion]:
    return await _heads_guard(
        suggest_department_heads(tenant.tenant_id, department_id, scope, site_id, country, session)
    )


@router.get("/department-heads/export")
async def export_department_head_rules(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> Response:
    content = await export_department_heads(tenant.tenant_id, session)
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="department-heads.csv"'},
    )


@router.post("/department-heads/import", response_model=ImportResult)
async def import_department_head_rules(
    request: Request,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> ImportResult:
    """Upload the filled-in sheet as the raw request body."""
    content = await request.body()
    if len(content) > 1_000_000:
        raise HTTPException(status_code=413, detail="The sheet is larger than 1 MB.")
    return await _heads_guard(
        import_department_heads(tenant.tenant_id, identity.user.id, content, session)
    )
