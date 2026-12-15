"""The HR directory creates Sites and Departments and fills HR-linked profiles."""

import os
import uuid
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.directory.models import DirectoryEmployee
from app.domains.ideas.models import Idea, IdeaStatus
from app.main import app
from tests.test_approval_builder_integration import _join

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)

HEADER = (
    "Username,First Name,Middle Name,Last Name,Location  Name,Department Name,"
    "Sub-Department Name,Business  Email Information Email Address,Manager User Sys ID,"
    "Manager,HOD  Job Relationships User ID,HOD  Job Relationships Name"
)


def hr_file(owner_email: str, suffix: str, owner_department: str = "Scale-up") -> bytes:
    rows = [
        ("100001", "Asha", "Mehta", owner_email, "Bavla", owner_department),
        ("100002", "Bina", "Rao", f"bina-{suffix}@example.com", "Bavla", "QA"),
        ("100003", "Chetan", "Iyer", f"chetan-{suffix}@example.com", "  Naroda ", "qa"),
        ("100004", "Dev", "Shah", f"dev-{suffix}@example.com", "", "Finance"),
    ]
    lines = [HEADER] + [
        f"{eid},{first},,{last},{site},{dept},,{email},,,,"
        for eid, first, last, email, site, dept in rows
    ]
    return "\n".join(lines).encode()


@pytest.mark.asyncio
async def test_hr_file_populates_sites_departments_and_profiles() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"hrorg-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    owner_email = f"owner-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    async with client() as platform:
        await platform.post(
            f"/api/v1/t/{settings.development_tenant_slug}/auth/sign-in",
            json={
                "email": str(settings.development_admin_email),
                "password": settings.development_admin_password.get_secret_value(),
            },
        )
        provisioned = await platform.post(
            f"/api/v1/t/{settings.development_tenant_slug}/platform/tenants",
            json={
                "slug": slug,
                "name": f"HR org {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Someone Else",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

    directory = f"{prefix}/admin/directory"
    master = f"{prefix}/admin/configuration/master-data"
    async with client() as owner:
        h = await _join(owner, tenant_id, prefix, owner_email)

        # Before any HR file the owner edits their own name.
        before = (await owner.get(f"{prefix}/profile")).json()
        assert before["hr_managed"] is False

        async def upload(content: bytes, name: str) -> dict:
            response = await owner.post(
                f"{directory}/upload",
                params={"file_name": name, "mode": "apply"},
                content=content,
                headers=h,
            )
            assert response.status_code == 200, response.text
            return response.json()

        draft = await owner.post(f"{prefix}/ideas", json={"title": "Before HR"}, headers=h)
        assert draft.status_code in (200, 201), draft.text
        assert draft.json().get("site_id") is None

        day1 = await upload(hr_file(owner_email, suffix), "hr-1.csv")
        assert day1["status"] == "applied", day1
        assert day1["summary"]["sites_added"] == 2
        assert day1["summary"]["departments_added"] == 3  # Scale-up, QA (any case), Finance

        sites = {item["name"]: item for item in (await owner.get(f"{master}/site")).json()}
        assert set(sites) == {"Bavla", "Naroda"}
        assert sites["Bavla"]["guidance"]["source"] == "hr"
        departments = {
            item["name"]: item for item in (await owner.get(f"{master}/department")).json()
        }
        assert set(departments) == {"Scale-up", "QA", "Finance"}
        assert set(departments["QA"]["site_ids"]) == {sites["Bavla"]["id"], sites["Naroda"]["id"]}
        assert departments["Scale-up"]["site_ids"] == [sites["Bavla"]["id"]]
        assert departments["Finance"]["applies_to_all_sites"] is True  # no site in HR

        # The owner is in the file: name, site and department come from HR, read-only.
        profile = (await owner.get(f"{prefix}/profile")).json()
        assert profile["hr_managed"] is True and profile["name_from_hr"] is True
        assert profile["display_name"] == "Asha Mehta"
        assert profile["site_id"] == sites["Bavla"]["id"]
        assert profile["department_id"] == departments["Scale-up"]["id"]
        # The idea saved without a site takes the HR one, so dashboards can place it.
        before_hr = (await owner.get(f"{prefix}/ideas/{draft.json()['id']}")).json()
        assert before_hr["site_id"] == sites["Bavla"]["id"]
        assert before_hr["department_id"] == departments["Scale-up"]["id"]

        # New ideas start with the HR site and department.
        catalog = (await owner.get(f"{prefix}/ideas/submission-catalog")).json()
        assert catalog["default_site_id"] == sites["Bavla"]["id"]
        assert catalog["default_department_id"] == departments["Scale-up"]["id"]
        body = {
            "display_name": "Asha Mehta",
            "settings": profile["settings"],
            "site_id": profile["site_id"],
            "department_id": profile["department_id"],
        }
        same = await owner.patch(f"{prefix}/profile", json=body, headers=h)
        assert same.status_code == 200, same.text
        moved = await owner.patch(
            f"{prefix}/profile",
            json={**body, "department_id": departments["QA"]["id"]},
            headers=h,
        )
        assert moved.status_code == 422 and "HR directory" in moved.text
        renamed = await owner.patch(
            f"{prefix}/profile", json={**body, "display_name": "Ash"}, headers=h
        )
        assert renamed.status_code == 422 and "HR directory" in renamed.text

        # An admin renames a site for display: HR still matches it, nothing is duplicated.
        renamed_site = await owner.patch(
            f"{master}/site/{sites['Bavla']['id']}", json={"name": "Bavla Unit 6"}, headers=h
        )
        assert renamed_site.status_code == 200, renamed_site.text

        # HR moves the owner to a new department: it's created and the profile follows.
        day2 = await upload(hr_file(owner_email, suffix, "Engineering"), "hr-2.csv")
        assert day2["summary"]["sites_added"] == 0
        assert day2["report"]["org"]["departments_added"] == ["Engineering"]
        profile = (await owner.get(f"{prefix}/profile")).json()
        assert profile["site_id"] == sites["Bavla"]["id"]
        engineering = next(item for item in profile["departments"] if item["name"] == "Engineering")
        assert profile["department_id"] == engineering["id"]
        assert len((await owner.get(f"{master}/site")).json()) == 2
        catalog = (await owner.get(f"{prefix}/ideas/submission-catalog")).json()
        assert catalog["default_department_id"] == engineering["id"]
        # An idea that already has a department keeps it when HR moves the person.
        kept = (await owner.get(f"{prefix}/ideas/{draft.json()['id']}")).json()
        assert kept["department_id"] == departments["Scale-up"]["id"]

        # Reports place an idea with no site of its own at its submitter's site.
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            idea = await session.get(Idea, uuid.UUID(draft.json()["id"]))
            assert idea is not None
            idea.site_id = None
            idea.status = IdeaStatus.SUBMITTED
            idea.submitted_at = datetime.now(UTC)
        board = (await owner.get(f"{prefix}/ideas/leaderboard")).json()
        assert [row["name"] for row in board["sites"]] == ["Bavla Unit 6"]
        dashboard = await owner.get(
            f"{prefix}/ideas/dashboard", params={"site_id": sites["Bavla"]["id"]}
        )
        assert dashboard.status_code == 200, dashboard.text

        # A location HR knows about shows on the admin Sites page without waiting for a sync.
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            record = await session.scalar(
                select(DirectoryEmployee).where(
                    DirectoryEmployee.tenant_id == tenant_id,
                    DirectoryEmployee.employee_id == "100002",
                )
            )
            assert record is not None
            record.location = "Dahej"
        listed = {item["name"] for item in (await owner.get(f"{master}/site")).json()}
        assert "Dahej" in listed
