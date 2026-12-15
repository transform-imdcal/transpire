"""A colleague's public profile, the savings opt-in, and asking from the profile."""

import os
import uuid
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.ideas.models import Idea, IdeaStatus, ProjectCharter
from app.main import app
from tests.test_idea_attachments_integration import PASSWORD, _invitation_token

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


async def _set_status(tenant_id: uuid.UUID, idea_id: str, status: IdeaStatus) -> None:
    async with session_factory() as session, session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        idea = await session.scalar(select(Idea).where(Idea.id == uuid.UUID(idea_id)))
        assert idea is not None
        idea.status = status
        idea.submitted_at = idea.submitted_at or datetime.now(UTC)
        idea.estimated_annual_saving = Decimal(500000)


@pytest.mark.asyncio
async def test_public_profile_and_requests_from_it() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"people-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    owner_email = f"owner-{suffix}@example.com"
    friend_email = f"friend-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async with client() as platform, client() as owner, client() as friend:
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
                "name": f"People {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Olivia Owner",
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

        oh = await join(owner, owner_email)
        invited = await owner.post(
            f"{prefix}/admin/invitations",
            json={
                "email": friend_email,
                "display_name": "Farah Friend",
                "role_key": "idea_submitter",
            },
            headers=oh,
        )
        assert invited.status_code in (200, 201, 202), invited.text
        fh = await join(friend, friend_email)
        people = {
            row["email"]: row["user_id"]
            for row in (await owner.get(f"{prefix}/projects/team-candidates")).json()
        }
        owner_id, friend_id = people[owner_email], people[friend_email]

        assert (await owner.get(f"{prefix}/people/{uuid.uuid4()}")).status_code == 404

        created = await owner.post(
            f"{prefix}/ideas",
            json={"title": "Faster changeovers", "idea_type": "kaizen"},
            headers=oh,
        )
        assert created.status_code in (200, 201), created.text
        idea_id = created.json()["id"]

        # Identity, coarse last sign-in, and nothing private.
        response = await owner.get(f"{prefix}/people/{friend_id}")
        assert response.status_code == 200, response.text
        seen = response.json()
        assert seen["display_name"] == "Farah Friend" and seen["role"] == "Contributor"
        assert seen["last_signed_in_on"] == datetime.now(UTC).date().isoformat()
        assert seen["can_request"] is True and seen["is_me"] is False
        assert len(seen["contribution"]["calendar"]) == 365
        for private in ("reporting_manager", "employee_id", "ideas", "projects", "settings"):
            assert private not in seen
        draft = next(item for item in seen["my_ideas"] if item["id"] == idea_id)
        assert "Submit the idea first" in draft["endorse_blocked"]
        assert draft["team_blocked"] == "Teams form once the idea is approved."

        # Endorsement from the profile uses the idea's own endpoint, then shows as asked.
        await _set_status(tenant_id, idea_id, IdeaStatus.SUBMITTED)
        asked = await owner.post(
            f"{prefix}/ideas/{idea_id}/endorsements", json={"user_ids": [friend_id]}, headers=oh
        )
        assert asked.status_code == 201, asked.text
        seen = (await owner.get(f"{prefix}/people/{friend_id}")).json()
        item = next(item for item in seen["my_ideas"] if item["id"] == idea_id)
        assert item["endorse_blocked"] == "Already asked to endorse this idea."

        # Team invitations: only to your own approved idea, once.
        early = await owner.post(
            f"{prefix}/people/{friend_id}/team-invitations", json={"idea_id": idea_id}, headers=oh
        )
        assert early.status_code == 409, early.text
        not_mine = await friend.post(
            f"{prefix}/people/{owner_id}/team-invitations", json={"idea_id": idea_id}, headers=fh
        )
        assert not_mine.status_code == 409, not_mine.text
        await _set_status(tenant_id, idea_id, IdeaStatus.APPROVED)
        added = await owner.post(
            f"{prefix}/people/{friend_id}/team-invitations", json={"idea_id": idea_id}, headers=oh
        )
        assert added.status_code == 201 and added.json() == {"outcome": "added_to_charter"}
        again = await owner.post(
            f"{prefix}/people/{friend_id}/team-invitations", json={"idea_id": idea_id}, headers=oh
        )
        assert again.status_code == 409 and "already on this team" in again.json()["detail"]
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            charter = await session.scalar(
                select(ProjectCharter).where(ProjectCharter.idea_id == uuid.UUID(idea_id))
            )
            assert charter is not None and "Farah Friend" in charter.team_members

        # "You and Olivia" on the friend's view; the idea counts on Olivia's record.
        theirs = (await friend.get(f"{prefix}/people/{owner_id}")).json()
        assert theirs["shared_ideas"] == [
            {
                "id": idea_id,
                "reference": theirs["shared_ideas"][0]["reference"],
                "title": "Faster changeovers",
                "status": "approved",
                "viewer_role": "team",
                "person_role": "owner",
            }
        ]
        assert theirs["contribution"]["submitted"] == 1
        assert theirs["contribution"]["approved"] == 1
        assert theirs["standing"]["rank"] == 1
        assert theirs["my_ideas"] == []  # Farah owns no ideas

        # Savings stay hidden until Olivia chooses to show them.
        mine = (await owner.get(f"{prefix}/people/{owner_id}")).json()
        assert mine["is_me"] is True and mine["can_request"] is False
        assert mine["contribution"]["savings_lakhs"] is None
        profile = (await owner.get(f"{prefix}/profile")).json()
        saved = await owner.patch(
            f"{prefix}/profile",
            json={
                "display_name": profile["display_name"],
                "settings": {**profile["settings"], "show_savings_on_profile": True},
            },
            headers=oh,
        )
        assert saved.status_code == 200, saved.text
        mine = (await owner.get(f"{prefix}/people/{owner_id}")).json()
        assert mine["contribution"]["savings_lakhs"] == 5.0  # an admin always sees money

        # Your own overview: the private parts of your profile.
        overview = (await owner.get(f"{prefix}/profile/overview")).json()
        assert overview["savings_lakhs"] == 5.0 and overview["savings_public"] is True
        assert overview["drafts"] == 0 and overview["join_requests"] == 0
        assert [(w["idea_id"], w["role"]) for w in overview["work"]] == [(idea_id, "owner")]
        assert overview["last_signed_in_at"] is not None
        hers = (await friend.get(f"{prefix}/profile/overview")).json()
        assert hers["endorsement_requests"] == 1 and hers["endorsements_given"] == 0
        assert [(w["idea_id"], w["role"]) for w in hers["work"]] == [(idea_id, "team")]
        assert hers["savings_public"] is False
