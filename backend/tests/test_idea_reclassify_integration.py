"""Workspace Admins reclassify a submitted idea: classification only, with a reason, audited."""

import os
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.models import AuditEvent
from app.domains.communications.models import EmailDelivery
from app.domains.ideas.models import Idea, IdeaStatus, ProjectCharter
from app.main import app
from tests.test_endorsements_leaderboard_integration import _submit
from tests.test_idea_attachments_integration import PASSWORD, _invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


@pytest.mark.asyncio
async def test_admin_reclassifies_submitted_idea() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"reclass-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    admin_email = f"admin-{suffix}@example.com"
    owner_email = f"owner-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async with client() as platform, client() as admin, client() as owner:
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
                "name": f"Reclassify {suffix}",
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
            await person.post(f"{prefix}/auth/sign-in", json={"email": email, "password": PASSWORD})
            return {"X-CSRF-Token": person.cookies.get(settings.csrf_cookie_name) or ""}

        ah = await join(admin, admin_email)
        invited = await admin.post(
            f"{prefix}/admin/invitations",
            json={"email": owner_email, "display_name": "Omar Owner", "role_key": "idea_submitter"},
            headers=ah,
        )
        assert invited.status_code in (200, 201, 202), invited.text
        oh = await join(owner, owner_email)

        master = f"{prefix}/admin/configuration/master-data"

        async def item(kind: str, name: str, **extra: object) -> str:
            created = await admin.post(
                f"{master}/{kind}",
                json={"name": name, "code": f"{name.lower().replace(' ', '_')}_{suffix}", **extra},
                headers=ah,
            )
            assert created.status_code in (200, 201), created.text
            return created.json()["id"]

        office = await item("site", "Office")
        bavla = await item("site", "Bavla")
        production = await item("department", "Production", site_ids=[bavla])

        created = await owner.post(
            f"{prefix}/ideas", json={"title": "Shorter changeover"}, headers=oh
        )
        idea_id = created.json()["id"]
        url = f"{prefix}/ideas/{idea_id}/reclassify"
        body = {"idea_type": "kaizen", "site_id": bavla, "reason": "Work happens at Bavla."}

        # A draft is still the owner's to classify.
        draft = await admin.post(url, json=body, headers=ah)
        assert draft.status_code == 403, draft.text

        await _submit(tenant_id, idea_id, saving=100000)
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            idea = await session.get(Idea, uuid.UUID(idea_id))
            assert idea is not None
            idea.site_id = uuid.UUID(office)
            idea.status = IdeaStatus.APPROVED
            # A charter that followed the idea's site.
            session.add(
                ProjectCharter(tenant_id=tenant_id, idea_id=idea.id, site_id=uuid.UUID(office))
            )

        # Only Workspace Admins, never the owner through this route.
        mine = await owner.post(url, json=body, headers=oh)
        assert mine.status_code == 403, mine.text
        summary = (await owner.get(f"{prefix}/ideas/{idea_id}/summary")).json()
        assert summary["reclassify"] is None

        as_admin = (await admin.get(f"{prefix}/ideas/{idea_id}/summary")).json()
        assert as_admin["reclassify"]["site_id"] == office

        # The department must belong to the site; a reason is required; something must change.
        wrong = await admin.post(
            url, json={**body, "site_id": office, "department_id": production}, headers=ah
        )
        assert wrong.status_code == 422 and "site" in wrong.json()["detail"]
        silent = await admin.post(url, json={**body, "reason": ""}, headers=ah)
        assert silent.status_code == 422
        same = await admin.post(url, json={**body, "site_id": office}, headers=ah)
        assert same.status_code == 422 and "Nothing changed" in same.json()["detail"]
        project = await admin.post(url, json={**body, "idea_type": "project"}, headers=ah)
        assert project.status_code == 422 and "project category" in project.json()["detail"]

        done = await admin.post(
            url,
            json={
                **body,
                "idea_type": "project",
                "project_category": "Lean Six Sigma",
                "department_id": production,
            },
            headers=ah,
        )
        assert done.status_code == 200, done.text
        fields = {change["field"]: change for change in done.json()["changes"]}
        assert fields["Site"]["from"] == "Office" and fields["Site"]["to"] == "Bavla"
        assert fields["Idea type"]["to"] == "Project"
        assert fields["Department"]["to"] == "Production"

        after = (await owner.get(f"{prefix}/ideas/{idea_id}/summary")).json()
        assert after["site"] == "Bavla" and after["department"] == "Production"
        assert after["idea_type"] == "project"
        assert after["title"] == "Shorter changeover"

        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            charter = await session.scalar(
                select(ProjectCharter).where(ProjectCharter.idea_id == uuid.UUID(idea_id))
            )
            assert charter is not None and str(charter.site_id) == bavla
            event = await session.scalar(
                select(AuditEvent).where(
                    AuditEvent.tenant_id == tenant_id, AuditEvent.event_type == "idea.reclassified"
                )
            )
            assert event is not None and event.details["reason"] == "Work happens at Bavla."
            email = await session.scalar(
                select(EmailDelivery).where(
                    EmailDelivery.tenant_id == tenant_id,
                    EmailDelivery.template_key == "idea_reclassified",
                    EmailDelivery.recipient == owner_email,
                )
            )
            assert email is not None
