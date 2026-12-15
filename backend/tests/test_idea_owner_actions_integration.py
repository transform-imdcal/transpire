"""Workspace Admins don't act on other people's ideas: team requests and endorsements are the owner's."""

import os
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.ideas.models import Idea, IdeaStatus
from app.main import app
from tests.test_endorsements_leaderboard_integration import _submit
from tests.test_idea_attachments_integration import PASSWORD, _invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


@pytest.mark.asyncio
async def test_admin_cannot_answer_join_requests_or_ask_endorsements_for_others() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"owneract-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    admin_email = f"admin-{suffix}@example.com"
    owner_email = f"owner-{suffix}@example.com"
    colleague_email = f"colleague-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async with client() as platform, client() as admin, client() as owner, client() as colleague:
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
                "name": f"Owner actions {suffix}",
                "first_admin_email": admin_email,
                "first_admin_name": "Avery Admin",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

        async def join(person: httpx.AsyncClient, email: str) -> dict[str, str]:
            accepted = await person.post(
                "/api/v1/auth/invitations/accept",
                json={"token": await _invitation_token(tenant_id, email), "new_password": PASSWORD},
            )
            assert accepted.status_code == 200, accepted.text
            signed = await person.post(
                f"{prefix}/auth/sign-in", json={"email": email, "password": PASSWORD}
            )
            assert signed.status_code == 200, signed.text
            return {"X-CSRF-Token": person.cookies.get(settings.csrf_cookie_name) or ""}

        ah = await join(admin, admin_email)
        for email, name in ((owner_email, "Omar Owner"), (colleague_email, "Cara Colleague")):
            invited = await admin.post(
                f"{prefix}/admin/invitations",
                json={"email": email, "display_name": name, "role_key": "idea_submitter"},
                headers=ah,
            )
            assert invited.status_code in (200, 201, 202), invited.text
        oh = await join(owner, owner_email)
        ch = await join(colleague, colleague_email)

        created = await owner.post(f"{prefix}/ideas", json={"title": "Owner's idea"}, headers=oh)
        assert created.status_code in (200, 201), created.text
        idea_id = created.json()["id"]
        await _submit(tenant_id, idea_id, saving=100000)
        # People can ask to join once an idea is approved.
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            idea = await session.get(Idea, uuid.UUID(idea_id))
            assert idea is not None
            idea.status = IdeaStatus.APPROVED

        asked = await colleague.post(
            f"{prefix}/ideas/{idea_id}/join-requests", json={"message": "Count me in"}, headers=ch
        )
        assert asked.status_code == 201, asked.text

        # The admin sees the idea but not the request, and can't answer it.
        as_admin = (await admin.get(f"{prefix}/ideas/{idea_id}/summary")).json()
        assert as_admin["join_requests"] == []
        as_owner = (await owner.get(f"{prefix}/ideas/{idea_id}/summary")).json()
        request_id = as_owner["join_requests"][0]["id"]
        refused = await admin.post(
            f"{prefix}/ideas/{idea_id}/join-requests/{request_id}/accept", headers=ah
        )
        assert refused.status_code == 403, refused.text

        # Endorsements are asked for by the owner only.
        colleague_id = next(
            row["user_id"]
            for row in (await owner.get(f"{prefix}/projects/team-candidates")).json()
            if row["email"] == colleague_email
        )
        admin_ask = await admin.post(
            f"{prefix}/ideas/{idea_id}/endorsements", json={"user_ids": [colleague_id]}, headers=ah
        )
        assert admin_ask.status_code in (403, 409), admin_ask.text
        panel = (await admin.get(f"{prefix}/ideas/{idea_id}/endorsements")).json()
        assert panel["can_request"] is False

        # The owner answers the request.
        accepted = await owner.post(
            f"{prefix}/ideas/{idea_id}/join-requests/{request_id}/accept", headers=oh
        )
        assert accepted.status_code == 204, accepted.text
