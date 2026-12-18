"""Department heads kept as layered rules (site, then country, then group), used by the
"Department head" approval step, suggested from the HR reporting tree and checked on sync."""

import os
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.main import app
from tests.test_approval_builder_integration import HEADER, _join

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


def _file(suffix: str, rows: list[tuple[str, str, str, str, str | None]]) -> bytes:
    """Rows: (ID, name, location, department, manager ID). The HoD column is the manager."""
    lines = [HEADER]
    for employee_id, name, location, department, manager in rows:
        first, last = name.split(" ")
        lines.append(
            f"{employee_id},{first},,{last},{location},{department},,"
            f"{first.lower()}-{suffix}@example.com,{manager or ''},,{manager or ''},"
        )
    return "\n".join(lines).encode()


@pytest.mark.asyncio
async def test_department_heads_route_by_site_country_and_group() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"heads-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    owner_email = f"owner-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    # Head of IT India (Ayesha) reports to a global CTO who is also in IT, in London. Network's
    # functional head (Neel) is Umang's HoD in the HR file but is not the head of IT.
    staff = [
        ("900001", "Carl Global", "London", "IT", None),
        ("900002", "Ayesha Khan", "Bavla", "IT", "900001"),
        ("900003", "Neel Network", "Bavla", "IT", "900002"),
        ("900004", "Umang Prajapati", "Bavla", "IT", "900003"),
        ("900005", "Ravi Plant", "Ahmedabad", "IT", "900002"),
    ]
    email = {
        name.split(" ")[0]: f"{name.split(' ')[0].lower()}-{suffix}@example.com"
        for _, name, *_ in staff
    }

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
                "name": f"Heads {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Heads Owner",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

    async with client() as owner, client() as umang:
        owner_h = await _join(owner, tenant_id, prefix, owner_email)
        source = (await owner.get(f"{prefix}/admin/directory")).json()["sources"][0]
        await owner.put(
            f"{prefix}/admin/directory/sources/{source['id']}",
            json={"name": source["name"], "allowed_email_domains": ["example.com"]},
            headers=owner_h,
        )
        upload = f"{prefix}/admin/directory/upload"
        applied = await owner.post(
            upload,
            params={"file_name": "hr.csv", "mode": "apply"},
            content=_file(suffix, staff),
            headers=owner_h,
        )
        assert applied.json()["status"] == "applied", applied.text
        awaiting = (
            await owner.get(
                f"{prefix}/admin/directory/employees", params={"review": "pending", "limit": 100}
            )
        ).json()
        await owner.post(
            f"{prefix}/admin/directory/employees/verify",
            json={"employee_ids": [e["employee_id"] for e in awaiting]},
            headers=owner_h,
        )
        umang_h = await _join(umang, tenant_id, prefix, email["Umang"])
        for name in ("Carl", "Ayesha", "Neel", "Ravi"):
            async with client() as other:
                await _join(other, tenant_id, prefix, email[name])

        # Countries on the sites HR created.
        sites = {
            s["name"]: s
            for s in (await owner.get(f"{prefix}/admin/configuration/master-data/site")).json()
        }
        for name, country in (
            ("Bavla", "India"),
            ("Ahmedabad", "India"),
            ("London", "United Kingdom"),
        ):
            patched = await owner.patch(
                f"{prefix}/admin/configuration/master-data/site/{sites[name]['id']}",
                json={"country": country},
                headers=owner_h,
            )
            assert patched.status_code == 200, patched.text
            assert patched.json()["country"] == country

        # Site and department codes can be changed; a code in use is refused.
        bavla_url = f"{prefix}/admin/configuration/master-data/site/{sites['Bavla']['id']}"
        recoded = await owner.patch(bavla_url, json={"code": "bavla_plant"}, headers=owner_h)
        assert recoded.status_code == 200, recoded.text
        assert recoded.json()["code"] == "bavla_plant"
        taken = await owner.patch(
            bavla_url, json={"code": sites["London"]["code"]}, headers=owner_h
        )
        assert taken.status_code == 409, taken.text
        bad = await owner.patch(bavla_url, json={"code": "Bavla Plant"}, headers=owner_h)
        assert bad.status_code == 422
        departments = (
            await owner.get(f"{prefix}/admin/configuration/master-data/department")
        ).json()
        it_url = f"{prefix}/admin/configuration/master-data/department/{departments[0]['id']}"
        dept = await owner.patch(it_url, json={"code": "information_technology"}, headers=owner_h)
        assert dept.status_code == 200, dept.text
        categories = (await owner.get(f"{prefix}/admin/configuration/master-data/category")).json()
        if categories:
            refused = await owner.patch(
                f"{prefix}/admin/configuration/master-data/category/{categories[0]['id']}",
                json={"code": "renamed_category"},
                headers=owner_h,
            )
            assert refused.status_code == 409, refused.text

        heads_url = f"{prefix}/admin/configuration/department-heads"
        overview = (await owner.get(heads_url)).json()
        assert overview["countries"] == ["India", "United Kingdom"]
        it = next(d for d in overview["departments"] if d["name"] == "IT")
        members = {m["email"]: m["id"] for m in (await owner.get(f"{prefix}/admin/members")).json()}

        # Suggestions for IT in India rank Ayesha first; the CTO in London is not in India.
        suggested = await owner.get(
            f"{heads_url}/suggestions",
            params={"department_id": it["id"], "scope": "country", "country": "India"},
        )
        assert suggested.status_code == 200, suggested.text
        assert [s["display_name"] for s in suggested.json()][:2] == ["Ayesha Khan", "Neel Network"]
        assert suggested.json()[0]["reports"] == 3

        async def set_head(scope: str, who: str, **place: str) -> dict:
            saved = await owner.put(
                heads_url,
                json={
                    "department_id": it["id"],
                    "scope": scope,
                    "membership_id": members[email[who]],
                    **place,
                },
                headers=owner_h,
            )
            assert saved.status_code == 200, saved.text
            return saved.json()

        await set_head("group", "Carl")
        await set_head("country", "Ayesha", country="india")
        refused = await owner.put(
            heads_url,
            json={
                "department_id": it["id"],
                "scope": "country",
                "country": "France",
                "membership_id": members[email["Ayesha"]],
            },
            headers=owner_h,
        )
        assert refused.status_code == 409

        stages = [
            {
                "key": "head",
                "name": "Head of IT",
                "source": "dynamic",
                "relationship": "department_head",
            },
            {"key": "rm", "name": "RM", "source": "dynamic", "relationship": "reporting_manager"},
        ]
        flow = [{"type": "step", "key": "head"}, {"type": "step", "key": "rm"}]

        async def preview(employee_id: str) -> dict:
            got = await owner.post(
                f"{prefix}/admin/configuration/workflows/preview",
                json={
                    "stages": stages,
                    "flow": flow,
                    "employee_id": employee_id,
                    "idea": {"idea_type": "kaizen"},
                },
                headers=owner_h,
            )
            assert got.status_code == 200, got.text
            return got.json()["steps"][0]

        step = await preview("900004")
        assert [a["display_name"] for a in step["approvers"]] == ["Ayesha Khan"]
        assert "India rule" in step["note"]
        # London has no site or country rule for IT: the group rule answers.
        london = await preview("900001")
        assert london["outcome"] == "skipped"  # the CTO cannot approve their own idea
        assert "whole group" in london["note"]

        # A site rule beats the country rule, and removing it falls back again.
        after_site = await set_head("site", "Neel", site_id=sites["Bavla"]["id"])
        assert [a["display_name"] for a in (await preview("900004"))["approvers"]] == [
            "Neel Network"
        ]
        assert [a["display_name"] for a in (await preview("900005"))["approvers"]] == [
            "Ayesha Khan"
        ]
        site_rule = next(r for r in after_site["rules"] if r["scope"] == "site")
        removed = await owner.delete(f"{heads_url}/{site_rule['id']}", headers=owner_h)
        assert removed.status_code == 200, removed.text
        assert [a["display_name"] for a in (await preview("900004"))["approvers"]] == [
            "Ayesha Khan"
        ]

        # Published, a submitted idea goes to the Head of IT India.
        workflow = (await owner.get(f"{prefix}/admin/configuration/workflows/contracts")).json()[0]
        versions_url = f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions"
        owner_member = members[owner_email]
        fixed = {
            "key": "admin",
            "name": "OE",
            "source": "person",
            "assignee_membership_id": owner_member,
        }
        draft = await owner.post(
            versions_url,
            json={"stages": [*stages, fixed], "flow": [*flow, {"type": "step", "key": "admin"}]},
            headers=owner_h,
        )
        assert draft.status_code == 201, draft.text
        assert draft.json()["stages"][0]["relationship"] == "department_head"
        published = await owner.post(
            f"{versions_url}/{draft.json()['id']}/publish", headers=owner_h
        )
        assert published.status_code == 204, published.text
        category = await owner.post(
            f"{prefix}/admin/configuration/master-data/category",
            json={"code": "spd", "name": "Speed", "guidance": {"pillar": "delivery"}},
            headers=owner_h,
        )
        sub = await owner.post(
            f"{prefix}/admin/configuration/master-data/subcategory",
            json={"code": "flow", "name": "Flow", "parent_id": category.json()["id"]},
            headers=owner_h,
        )
        idea = {
            "idea_type": "kaizen",
            "title": "Faster laptop provisioning",
            "category_id": category.json()["id"],
            "subcategory_id": sub.json()["id"],
            "problem_statement": "New joiners wait two days for a laptop.",
            "business_case": "Ready on day one.",
            "measure_name": "Wait",
            "current_state": "2 days",
            "target_state": "0 days",
            "impacts": ["delivery"],
            "estimated_annual_saving": "1000",
        }
        created = await umang.post(f"{prefix}/ideas", json=idea, headers=umang_h)
        assert created.status_code == 201, created.text
        sent = await umang.post(
            f"{prefix}/ideas/{created.json()['id']}/submit", json=idea, headers=umang_h
        )
        assert sent.status_code == 200, sent.text
        record = (await owner.get(f"{prefix}/ideas/{created.json()['id']}")).json()
        pending = [s for s in record["approval_stages"] if s["status"] == "pending"]
        assert [(s["stage_key"], s["assignee_name"]) for s in pending] == [("head", "Ayesha Khan")]

        # Ayesha moves to Leadership in HR: the rule is flagged; an admin can keep her.
        moved = [row if row[0] != "900002" else (*row[:3], "Leadership", row[4]) for row in staff]
        applied = await owner.post(
            upload,
            params={"file_name": "hr2.csv", "mode": "apply"},
            content=_file(suffix, moved),
            headers=owner_h,
        )
        assert applied.json()["status"] == "applied", applied.text
        flagged = next(
            r for r in (await owner.get(heads_url)).json()["rules"] if r["scope"] == "country"
        )
        assert flagged["attention"] == "moved_department"
        assert "Leadership" in flagged["attention_note"]
        kept = await owner.post(f"{heads_url}/{flagged['id']}/confirm", headers=owner_h)
        assert kept.status_code == 200, kept.text
        again = await owner.post(
            upload,
            params={"file_name": "hr3.csv", "mode": "apply"},
            content=_file(suffix, moved) + b"\n",
            headers=owner_h,
        )
        assert again.status_code == 200, again.text
        rule = next(
            r for r in (await owner.get(heads_url)).json()["rules"] if r["scope"] == "country"
        )
        assert rule["attention"] == ""

        # The spreadsheet round trip: download, add an Ahmedabad line, upload.
        exported = await owner.get(f"{heads_url}/export")
        assert exported.status_code == 200
        assert "Ayesha Khan" in exported.text
        sheet = exported.text + "IT,Site,Ahmedabad,900005,,\nIT,Site,Nowhere,900005,,\n"
        imported = await owner.post(f"{heads_url}/import", content=sheet.encode(), headers=owner_h)
        assert imported.status_code == 200, imported.text
        errors = imported.json()["errors"]
        assert len(errors) == 1 and errors[0].endswith("no site called “Nowhere”.")
        assert imported.json()["saved"] >= 3
        assert any(
            r["scope"] == "site" and r["head_name"] == "Ravi Plant"
            for r in (await owner.get(heads_url)).json()["rules"]
        )
