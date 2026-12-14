"""The Notifications centre (Workspace Admins) and each member's own email choices."""

from fastapi import APIRouter, HTTPException

from app.domains.communications.admin import (
    NotificationsAdminError,
    NotificationsCentre,
    PersonalEmailChoice,
    PreviewCommand,
    PreviewResult,
    get_notifications_centre,
    personal_email_choices,
    preview_notification,
    preview_rule,
    update_notifications_centre,
)
from app.domains.communications.policy import NotificationPolicy, NotificationRule
from app.domains.identity.dependencies import (
    AuthenticatedIdentity,
    SessionDependency,
    SettingsDependency,
    TenantAdminIdentity,
    TenantDependency,
)

router = APIRouter(tags=["notifications"])


@router.get("/admin/notifications", response_model=NotificationsCentre)
async def read_notifications(
    _: TenantAdminIdentity, tenant: TenantDependency, session: SessionDependency
) -> NotificationsCentre:
    return await get_notifications_centre(tenant.tenant_id, session)


@router.put("/admin/notifications", response_model=NotificationsCentre)
async def write_notifications(
    policy: NotificationPolicy,
    identity: TenantAdminIdentity,
    tenant: TenantDependency,
    session: SessionDependency,
) -> NotificationsCentre:
    try:
        return await update_notifications_centre(
            tenant.tenant_id, identity.user.id, policy, session
        )
    except NotificationsAdminError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/admin/notifications/preview", response_model=PreviewResult)
async def preview_email(
    command: PreviewCommand,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> PreviewResult:
    try:
        return await preview_notification(tenant.tenant_id, command, settings, session)
    except NotificationsAdminError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/admin/notifications/rules/preview")
async def preview_rule_recipients(
    rule: NotificationRule,
    _: TenantAdminIdentity,
    tenant: TenantDependency,
    settings: SettingsDependency,
    session: SessionDependency,
) -> list[dict[str, object]]:
    return await preview_rule(tenant.tenant_id, rule, settings, session)


@router.get("/profile/emails", response_model=list[PersonalEmailChoice])
async def read_my_email_choices(
    identity: AuthenticatedIdentity, tenant: TenantDependency, session: SessionDependency
) -> list[PersonalEmailChoice]:
    return await personal_email_choices(tenant.tenant_id, identity.user.id, session)
