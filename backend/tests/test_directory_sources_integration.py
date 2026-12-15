"""HR directory sources: a parent file and a thin subsidiary file side by side."""

import os
import time
import uuid

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.directory.controllers import account_link_conflict
from app.domains.directory.sync import inbox_folder, process_inbox
from app.domains.identity.models import Membership
from app.main import app
from tests.test_approval_builder_integration import _join

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)

PARENT_HEADER = (
    "Username,First Name,Middle Name,Last Name,Location  Name,Department Name,"
    "Sub-Department Name,Business  Email Information Email Address,Manager User Sys ID,"
    "Manager,HOD  Job Relationships User ID,HOD  Job Relationships Name"
)


def parent_file(suffix: str, departments: dict[str, str] | None = None) -> bytes:
    departments = departments or {}
    rows = [
        # Reports to a subsidiary RM (written in lower case) and a parent HoD.
        ("100001", "Asha", "Mehta", "du1019", "Dev Uday", "17583982", "Hiren Shah"),
        ("100002", "Bina", "Rao", "100001", "Asha Mehta", "17583982", "Hiren Shah"),
        ("17583982", "Hiren", "Shah", "", "", "", ""),
    ]
    lines = [PARENT_HEADER]
    for employee_id, first, last, rm, rm_name, hod, hod_name in rows:
        department = departments.get(employee_id, "Scale-up")
        lines.append(
            f"{employee_id},{first},,{last},Bavla,{department},Unit 6,"
            f"{first.lower()}-{suffix}@example.com,{rm},{rm_name},{hod},{hod_name}"
        )
    return "\n".join(lines).encode()


def subsidiary_file(rows: list[tuple[str, str]], extra_column: bool = False) -> bytes:
    header = "Employee Code,Email" + (",Grade" if extra_column else "")
    lines = [header] + [
        f"{employee_id},{email}" + (",G1" if extra_column else "") for employee_id, email in rows
    ]
    return "\n".join(lines).encode()


@pytest.mark.asyncio
async def test_parent_and_subsidiary_sources_stay_apart() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"sources-{suffix}"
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
                "name": f"Parent {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Sources Owner",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

    directory = f"{prefix}/admin/directory"
    async with client() as owner:
        h = await _join(owner, tenant_id, prefix, owner_email)
        overview = (await owner.get(directory)).json()
        assert len(overview["sources"]) == 1 and overview["sources"][0]["is_primary"]
        primary = overview["sources"][0]
        created = await owner.post(
            f"{directory}/sources",
            json={"name": "DU subsidiary", "allowed_email_domains": ["du.example.com"]},
            headers=h,
        )
        assert created.status_code == 201, created.text
        subsidiary = created.json()
        assert subsidiary["is_primary"] is False and subsidiary["slug"] == "du-subsidiary"
        duplicate_name = await owner.post(
            f"{directory}/sources", json={"name": "du Subsidiary"}, headers=h
        )
        assert duplicate_name.status_code == 409

        async def upload(content: bytes, source: dict, name: str) -> dict:
            response = await owner.post(
                f"{directory}/upload",
                params={"file_name": name, "mode": "apply", "source_id": source["id"]},
                content=content,
                headers=h,
            )
            assert response.status_code == 200, response.text
            return response.json()

        # Parent file: the subsidiary RM is referenced but not in any source yet.
        day1 = await upload(parent_file(suffix), primary, "parent-1.csv")
        assert day1["status"] == "applied" and day1["summary"]["new"] == 3
        unresolved = {item["employee_id"]: item for item in day1["report"]["unresolved"]}
        assert unresolved["DU1019"]["name"] == "Dev Uday"
        assert unresolved["DU1019"]["roles"] == ["Reporting manager"]

        # Thin subsidiary file: ID and email only. Names fall back to the parent file's RM
        # name column, then to the email.
        thin = subsidiary_file([("DU1019", "dev@du.example.com"), ("du2000", "sam@du.example.com")])
        sub1 = await upload(thin, subsidiary, "du-1.csv")
        assert sub1["status"] == "applied" and sub1["summary"]["new"] == 2, sub1
        assert sub1["report"]["unresolved"] == []
        people = {
            row["employee_id"]: row
            for row in (await owner.get(f"{directory}/employees", params={"limit": 100})).json()
        }
        assert people["DU1019"]["display_name"] == "Dev Uday"
        assert people["DU2000"]["display_name"] == "sam"
        assert people["DU1019"]["organisation"] == "DU subsidiary"
        assert people["100001"]["organisation"] == primary["name"]
        assert people["100001"]["manager_employee_id"] == "DU1019"
        assert people["100001"]["manager_name"] == "Dev Uday"

        # Each source judges "missing" among its own people only.
        day2 = await upload(parent_file(suffix, {"100002": "QA"}), primary, "parent-2.csv")
        assert day2["summary"]["missing"] == 0 and day2["summary"]["changed"] == 1
        sub2 = await upload(
            subsidiary_file([("DU1019", "dev@du.example.com")]), subsidiary, "du-2.csv"
        )
        assert sub2["summary"]["missing"] == 1  # DU2000, not anyone from the parent file
        sources = {item["id"]: item for item in (await owner.get(directory)).json()["sources"]}
        assert sources[primary["id"]]["employees_active"] == 3
        assert sources[subsidiary["id"]]["employees_missing"] == 1

        # The columns were pinned by the first file: a changed layout is refused, not guessed.
        changed = await upload(
            subsidiary_file([("DU1019", "dev@du.example.com")], extra_column=True),
            subsidiary,
            "du-3.csv",
        )
        assert changed["status"] == "rejected" and changed["report"]["columns_changed"]
        assert "column mapping for DU subsidiary" in changed["report"]["message"]

        # An admin re-maps from a sample: the new layout is accepted from then on.
        sample = subsidiary_file([("DU1019", "dev@du.example.com")], extra_column=True)
        preview = await owner.post(
            f"{directory}/sources/{subsidiary['id']}/mapping/preview",
            params={"file_name": "sample.csv"},
            content=sample,
            headers=h,
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["suggested"] == {"employee_id": "employee code", "email": "email"}
        missing_email = await owner.put(
            f"{directory}/sources/{subsidiary['id']}/mapping",
            json={
                "headers": preview.json()["headers"],
                "mapping": {"employee_id": "employee code"},
            },
            headers=h,
        )
        assert missing_email.status_code == 422 and "Email" in missing_email.json()["detail"]
        mapped = await owner.put(
            f"{directory}/sources/{subsidiary['id']}/mapping",
            json={"headers": preview.json()["headers"], "mapping": preview.json()["suggested"]},
            headers=h,
        )
        assert mapped.status_code == 200, mapped.text

        # IDs are unique across the group; the same email stays with the primary source.
        await owner.put(
            f"{directory}/sources/{subsidiary['id']}",
            json={
                "name": "DU subsidiary",
                "allowed_email_domains": ["du.example.com", "example.com"],
            },
            headers=h,
        )
        clash = subsidiary_file(
            [
                ("DU1019", "dev@du.example.com"),
                ("100002", "someone@du.example.com"),
                ("DU3000", f"bina-{suffix}@example.com"),
            ],
            extra_column=True,
        )
        sub3 = await upload(clash, subsidiary, "du-4.csv")
        assert sub3["status"] == "applied", sub3
        reasons = " | ".join(item["reason"] for item in sub3["report"]["review"])
        assert "100002 is already in" in reasons
        assert "already belongs to 100002" in reasons
        people = {
            row["employee_id"]: row
            for row in (await owner.get(f"{directory}/employees", params={"limit": 100})).json()
        }
        assert people["100002"]["organisation"] == primary["name"]
        assert people["DU3000"]["email"] is None

        # A file-name pattern: an upload is only warned, an inbox drop is rejected.
        patterned = await owner.put(
            f"{directory}/sources/{subsidiary['id']}",
            json={
                "name": "DU subsidiary",
                "allowed_email_domains": ["du.example.com", "example.com"],
                "file_name_pattern": "du-*",
            },
            headers=h,
        )
        assert patterned.json()["file_name_pattern"] == "du-*", patterned.text
        warned = await owner.post(
            f"{directory}/upload",
            params={"file_name": "parent-9.csv", "mode": "preview", "source_id": subsidiary["id"]},
            content=clash,
            headers=h,
        )
        assert "does not match" in warned.json()["report"]["name_warning"], warned.text
        fitting = await owner.post(
            f"{directory}/upload",
            params={"file_name": "DU-9.csv", "mode": "preview", "source_id": subsidiary["id"]},
            content=clash,
            headers=h,
        )
        assert "name_warning" not in fitting.json()["report"]
        folder = inbox_folder(settings, slug, subsidiary["slug"])
        folder.mkdir(parents=True, exist_ok=True)
        stray = folder / "parent-9.csv"
        stray.write_bytes(clash)
        os.utime(stray, (time.time() - 3600, time.time() - 3600))
        async with session_factory() as session:
            runs = await process_inbox(
                tenant_id=tenant_id,
                tenant_slug=slug,
                actor=None,
                settings=settings,
                session=session,
                source_id=uuid.UUID(subsidiary["id"]),
            )
        assert [run.status for run in runs] == ["rejected"]
        assert runs[0].report["name_mismatch"] is True
        assert not stray.exists() and any((folder / "rejected").glob("*-parent-9.csv"))

        # An exact file name: only that name is accepted.
        exact = await owner.put(
            f"{directory}/sources/{subsidiary['id']}",
            json={
                "name": "DU subsidiary",
                "allowed_email_domains": ["du.example.com", "example.com"],
                "file_name_pattern": "DU_Master.csv",
                "file_name_match": "exact",
            },
            headers=h,
        )
        assert exact.json()["file_name_match"] == "exact", exact.text
        for name, fits in (("du_master.csv", True), ("DU_Master_old.csv", False)):
            checked = await owner.post(
                f"{directory}/upload",
                params={"file_name": name, "mode": "preview", "source_id": subsidiary["id"]},
                content=clash,
                headers=h,
            )
            assert ("name_warning" not in checked.json()["report"]) is fits, checked.text

        # Departments: the parent's come from its HR file, never custom.
        choices = (await owner.get(f"{directory}/sources/{primary['id']}/departments")).json()
        assert choices["origin"] == "hr" and choices["choices"] == ["QA", "Scale-up"]
        refused = await owner.put(
            f"{directory}/employees/100001/department", json={"department": "Made up"}, headers=h
        )
        assert refused.status_code == 409
        no_custom = await owner.post(
            f"{directory}/sources/{primary['id']}/departments", json={"name": "Extra"}, headers=h
        )
        assert no_custom.status_code == 409
        edited = await owner.put(
            f"{directory}/employees/100001/department", json={"department": "qa"}, headers=h
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["department"] == "QA" and edited.json()["department_edited"]
        assert edited.json()["hr_department"] == "Scale-up"
        assert edited.json()["sub_department"] == ""
        kept = await owner.put(
            f"{directory}/employees/17583982/department", json={"department": "QA"}, headers=h
        )
        assert kept.json()["department_edited"] is True

        # The subsidiary has no departments in its file: admins keep its list.
        sub_choices = (
            await owner.get(f"{directory}/sources/{subsidiary['id']}/departments")
        ).json()
        assert sub_choices == {"origin": "admin", "choices": [], "added": []}
        by_employee = await owner.get(f"{directory}/employees/du1019/departments")
        assert by_employee.json() == sub_choices
        empty = await owner.put(
            f"{directory}/employees/DU1019/department", json={"department": "R&D"}, headers=h
        )
        assert empty.status_code == 409 and "no departments yet" in empty.json()["detail"]
        added = await owner.post(
            f"{directory}/sources/{subsidiary['id']}/departments", json={"name": "R&D"}, headers=h
        )
        assert added.json()["choices"] == ["R&D"]
        twice = await owner.post(
            f"{directory}/sources/{subsidiary['id']}/departments", json={"name": "r&d"}, headers=h
        )
        assert twice.status_code == 409
        assigned = await owner.put(
            f"{directory}/employees/DU1019/department", json={"department": "r&d"}, headers=h
        )
        assert assigned.json()["department"] == "R&D"
        in_use = await owner.delete(
            f"{directory}/sources/{subsidiary['id']}/departments",
            params={"name": "R&D"},
            headers=h,
        )
        assert in_use.status_code == 409
        renamed = await owner.patch(
            f"{directory}/sources/{subsidiary['id']}/departments",
            json={"previous": "R&D", "name": "Research"},
            headers=h,
        )
        assert renamed.json()["choices"] == ["Research"]
        after_rename = {
            row["employee_id"]: row
            for row in (
                await owner.get(f"{directory}/employees", params={"query": "DU1019"})
            ).json()
        }
        assert after_rename["DU1019"]["department"] == "Research"

        # HR wins: a new department from HR replaces the edit; the same HR value keeps it.
        day3 = await upload(
            parent_file(suffix, {"100001": "Ops", "100002": "QA"}), primary, "parent-3.csv"
        )
        assert day3["summary"]["department_replaced"] == 1, day3
        assert day3["report"]["department_replaced"][0]["employee_id"] == "100001"
        people = {
            row["employee_id"]: row
            for row in (await owner.get(f"{directory}/employees", params={"limit": 100})).json()
        }
        assert people["100001"]["department"] == "Ops"
        assert people["100001"]["department_edited"] is False
        assert people["17583982"]["department"] == "QA"
        assert people["17583982"]["department_edited"] is True

        # The primary cannot be removed; a source with employees cannot either.
        assert (
            await owner.delete(f"{directory}/sources/{primary['id']}", headers=h)
        ).status_code == 409
        assert (
            await owner.delete(f"{directory}/sources/{subsidiary['id']}", headers=h)
        ).status_code == 409
        spare = await owner.post(f"{directory}/sources", json={"name": "Spare"}, headers=h)
        assert (
            await owner.delete(f"{directory}/sources/{spare.json()['id']}", headers=h)
        ).status_code == 204

        # Reporting manager / HoD steps skip when nobody is found, whatever the fallback.
        stages = [
            {
                "key": "rm",
                "name": "Reporting manager",
                "source": "dynamic",
                "relationship": "reporting_manager",
                "on_unresolved": "fallback_admin",
            },
        ]
        workflow = (await owner.get(f"{prefix}/admin/configuration/workflows/contracts")).json()[0]
        preview_url = f"{prefix}/admin/configuration/workflows/preview"
        for employee_id, phrase in (
            ("du2000", "none recorded"),  # thin row: no RM in their source
            ("100001", "no TRANSPIRE account"),  # RM is in the subsidiary, not yet invited
        ):
            result = (
                await owner.post(
                    preview_url, json={"stages": stages, "employee_id": employee_id}, headers=h
                )
            ).json()
            assert result["steps"][0]["outcome"] == "skipped", result
            assert phrase in result["steps"][0]["note"]
        dynamic_only = await owner.post(
            f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions",
            json={"stages": stages},
            headers=h,
        )
        assert dynamic_only.status_code == 201, dynamic_only.text
        assert dynamic_only.json()["stages"][0]["on_unresolved"] == "skip"
        publish = await owner.post(
            f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions/"
            f"{dynamic_only.json()['id']}/publish",
            headers=h,
        )
        assert publish.status_code == 409
        assert "fixed approver" in publish.json()["detail"]

        # One account belongs to one employee ID.
        verified = await owner.post(
            f"{directory}/employees/verify", json={"employee_ids": ["100002"]}, headers=h
        )
        assert len(verified.json()["invited"]) == 1, verified.text
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            membership = await session.scalar(
                select(Membership).where(
                    Membership.tenant_id == tenant_id, Membership.employee_number == "100002"
                )
            )
            assert membership is not None
            assert (
                await account_link_conflict(
                    session, tenant_id, membership.user_id, "100002", "DU3000"
                )
                == "This account belongs to employee 100002."
            )
            assert (
                await account_link_conflict(
                    session, tenant_id, membership.user_id, "100002", "100002"
                )
                is None
            )
