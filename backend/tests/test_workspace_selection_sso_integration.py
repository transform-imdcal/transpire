import os
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import delete

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.identity.models import TenantSSOConfiguration
from app.main import app
from tests.test_workspace_roles_integration import _latest_invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)

PASSWORD = "Secure-selection-password#2026"


@pytest.mark.asyncio
async def test_password_selection_cannot_open_sso_required_workspace() -> None:
    """A password sign-in's selection token must not open a workspace that requires SSO."""
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    email = f"multi-{suffix}@example.com"
    platform_prefix = f"/api/v1/t/{settings.development_tenant_slug}"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    tenant_ids: dict[str, uuid.UUID] = {}
    async with client() as platform:
        await platform.post(
            f"{platform_prefix}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        csrf = {"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""}
        for name in ("pw-a", "pw-b", "sso"):
            slug = f"sel-{name}-{suffix}"
            provisioned = await platform.post(
                f"{platform_prefix}/platform/tenants",
                json={
                    "slug": slug,
                    "name": slug,
                    "first_admin_email": email,
                    "first_admin_name": "Multi Workspace",
                },
                headers=csrf,
            )
            assert provisioned.status_code == 201, provisioned.text
            tenant_ids[name] = uuid.UUID(provisioned.json()["id"])
            token = await _latest_invitation_token(tenant_ids[name], email)
            async with client() as invitee:
                accepted = await invitee.post(
                    "/api/v1/auth/invitations/accept",
                    json={"token": token, "new_password": PASSWORD},
                )
                assert accepted.status_code == 200, accepted.text

    sso_tenant = tenant_ids["sso"]
    async with session_factory() as session, session.begin():
        await apply_tenant_to_transaction(session, sso_tenant)
        session.add(
            TenantSSOConfiguration(
                tenant_id=sso_tenant,
                entra_directory_id=str(uuid.uuid4()),
                status="active",
                activated_at=datetime.now(UTC),
            )
        )

    try:
        async with client() as attacker:
            signed_in = await attacker.post(
                "/api/v1/auth/sign-in", json={"email": email, "password": PASSWORD}
            )
            assert signed_in.status_code == 200, signed_in.text
            body = signed_in.json()
            assert body["selection_required"] is True
            offered = {uuid.UUID(w["id"]) for w in body["workspaces"]}
            assert offered == {tenant_ids["pw-a"], tenant_ids["pw-b"]}

            refused = await attacker.post(
                "/api/v1/auth/select-workspace",
                json={"selection_token": body["selection_token"], "tenant_id": str(sso_tenant)},
            )
            assert refused.status_code >= 400, refused.text
            assert settings.session_cookie_name not in attacker.cookies

            # The same token still opens a password workspace it was offered for.
            allowed = await attacker.post(
                "/api/v1/auth/select-workspace",
                json={
                    "selection_token": body["selection_token"],
                    "tenant_id": str(tenant_ids["pw-a"]),
                },
            )
            assert allowed.status_code == 200, allowed.text
    finally:
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, sso_tenant)
            await session.execute(
                delete(TenantSSOConfiguration).where(TenantSSOConfiguration.tenant_id == sso_tenant)
            )
