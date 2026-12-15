"""A resent invitation that is accepted leaves no "revoked" invitation behind on People."""

import os
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.main import app
from tests.test_idea_attachments_integration import PASSWORD, _invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


@pytest.mark.asyncio
async def test_resent_then_accepted_invitation_is_not_listed_as_revoked() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"resend-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    admin_email = f"admin-{suffix}@example.com"
    person_email = f"person-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async with client() as platform, client() as admin, client() as person:
        dev = f"/api/v1/t/{settings.development_tenant_slug}"
        await platform.post(
            f"{dev}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        provisioned = await platform.post(
            f"{dev}/platform/tenants",
            json={
                "slug": slug,
                "name": f"Resend {suffix}",
                "first_admin_email": admin_email,
                "first_admin_name": "Avery Admin",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

        accepted = await admin.post(
            "/api/v1/auth/invitations/accept",
            json={
                "token": await _invitation_token(tenant_id, admin_email),
                "new_password": PASSWORD,
            },
        )
        assert accepted.status_code == 200, accepted.text
        await admin.post(
            f"{prefix}/auth/sign-in", json={"email": admin_email, "password": PASSWORD}
        )
        h = {"X-CSRF-Token": admin.cookies.get(settings.csrf_cookie_name) or ""}

        invited = await admin.post(
            f"{prefix}/admin/invitations",
            json={
                "email": person_email,
                "display_name": "Pat Person",
                "role_key": "idea_submitter",
            },
            headers=h,
        )
        assert invited.status_code in (200, 201, 202), invited.text
        first_token = await _invitation_token(tenant_id, person_email)
        pending = {
            item["email"]: item for item in (await admin.get(f"{prefix}/admin/invitations")).json()
        }
        resent = await admin.post(
            f"{prefix}/admin/invitations/{pending[person_email]['id']}/resend", headers=h
        )
        assert resent.status_code in (200, 201, 202), resent.text
        second_token = await _invitation_token(tenant_id, person_email)
        assert second_token != first_token

        joined = await person.post(
            "/api/v1/auth/invitations/accept",
            json={"token": second_token, "new_password": PASSWORD},
        )
        assert joined.status_code == 200, joined.text

        # Active now: no invitation row (revoked or otherwise) for them on People.
        listed = (await admin.get(f"{prefix}/admin/invitations")).json()
        assert person_email not in {item["email"] for item in listed}
        members = {
            item["email"]: item for item in (await admin.get(f"{prefix}/admin/members")).json()
        }
        assert members[person_email]["status"] == "active"

        # The old link from before the resend is dead.
        reused = await person.post(
            "/api/v1/auth/invitations/accept", json={"token": first_token, "new_password": PASSWORD}
        )
        assert reused.status_code != 200
