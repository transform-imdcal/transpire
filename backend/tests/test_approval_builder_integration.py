import os
import uuid
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.communications.models import EmailDelivery
from app.domains.communications.security import decrypt_template_data
from app.main import app

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)

PASSWORD = "Secure-approval-builder#2026"
HEADER = (
    "Username,First Name,Middle Name,Last Name,Location  Name,Department Name,"
    "Sub-Department Name,Business  Email Information Email Address,Manager User Sys ID,"
    "Manager,HOD  Job Relationships User ID,HOD  Job Relationships Name"
)


def hr_file(
    suffix: str, rows: list[tuple[str, str, str | None, str | None]], location: str
) -> bytes:
    lines = [HEADER]
    for employee_id, name, manager, hod in rows:
        first, last = name.split(" ")
        lines.append(
            f"{employee_id},{first},,{last},{location},Scale-up,Unit - 06,"
            f"{first.lower()}-{suffix}@example.com,{manager or ''},,{hod or ''},"
        )
    return "\n".join(lines).encode()


async def _token(tenant_id: uuid.UUID, email: str) -> str:
    async with session_factory() as session, session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        delivery = await session.scalar(
            select(EmailDelivery)
            .where(EmailDelivery.tenant_id == tenant_id, EmailDelivery.recipient == email)
            .order_by(EmailDelivery.created_at.desc())
            .limit(1)
        )
    assert delivery is not None and delivery.encrypted_template_data is not None
    data = decrypt_template_data(delivery.encrypted_template_data, get_settings())
    return parse_qs(urlparse(str(data["action_url"])).query)["token"][0]


async def _join(client: httpx.AsyncClient, tenant_id: uuid.UUID, prefix: str, email: str) -> dict:
    accepted = await client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": await _token(tenant_id, email), "new_password": PASSWORD},
    )
    assert accepted.status_code == 200, accepted.text
    signed_in = await client.post(
        f"{prefix}/auth/sign-in", json={"email": email, "password": PASSWORD}
    )
    assert signed_in.status_code == 200, signed_in.text
    return {"X-CSRF-Token": client.cookies.get(get_settings().csrf_cookie_name) or ""}


@pytest.mark.asyncio
async def test_hr_directory_drives_dynamic_approvals() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"builder-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    owner_email = f"owner-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

    # Umang reports to Ravindrakumar; both roll up to Ashutosh (HoD). Ravindrakumar's
    # manager is also his HoD, and Ashutosh is the top of the chain.
    staff = [
        ("350395", "Umang Prajapati", "303359", "302992"),
        ("303359", "Ravindrakumar Patel", "302992", "302992"),
        ("302992", "Ashutosh Patel", None, None),
        ("400001", "Oscar Excellence", None, None),
        ("400002", "Fiona Finance", None, None),
    ]
    email = {
        name.split(" ")[0]: f"{name.split(' ')[0].lower()}-{suffix}@example.com"
        for _, name, _, _ in staff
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
                "name": f"Builder {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Builder Owner",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

    async with (
        client() as owner,
        client() as umang,
        client() as ravi,
        client() as ashu,
        client() as oscar,
        client() as fiona,
    ):
        owner_h = await _join(owner, tenant_id, prefix, owner_email)
        primary = (await owner.get(f"{prefix}/admin/directory")).json()["sources"][0]
        settings_saved = await owner.put(
            f"{prefix}/admin/directory/sources/{primary['id']}",
            json={"name": primary["name"], "allowed_email_domains": ["example.com"]},
            headers=owner_h,
        )
        assert settings_saved.status_code == 200, settings_saved.text

        # Preview changes nothing; apply loads everyone, awaiting verification.
        first = hr_file(suffix, staff, "Bavla")
        upload = f"{prefix}/admin/directory/upload"
        preview = await owner.post(
            upload,
            params={"file_name": "day1.csv", "mode": "preview"},
            content=first,
            headers=owner_h,
        )
        assert preview.status_code == 200, preview.text
        assert preview.json()["status"] == "previewed"
        assert preview.json()["summary"]["new"] == 5
        assert (await owner.get(f"{prefix}/admin/directory")).json()["employees_active"] == 0
        applied = await owner.post(
            upload,
            params={"file_name": "day1.csv", "mode": "apply"},
            content=first,
            headers=owner_h,
        )
        assert applied.json()["status"] == "applied", applied.text
        # Nobody is invited or active until an administrator verifies them.
        assert applied.json()["summary"]["awaiting_verification"] == 5
        assert applied.json()["summary"].get("invited") is None
        assert not any(
            m["email"] in email.values()
            for m in (await owner.get(f"{prefix}/admin/members")).json()
        )
        awaiting = (
            await owner.get(
                f"{prefix}/admin/directory/employees",
                params={"review": "pending", "limit": 100},
            )
        ).json()
        assert len(awaiting) == 5 and all(not e["has_account"] for e in awaiting)
        first_id = awaiting[0]["employee_id"]
        excluded = await owner.post(
            f"{prefix}/admin/directory/employees/exclude",
            json={"employee_ids": [first_id]},
            headers=owner_h,
        )
        assert excluded.json() == {"excluded": 1}
        verified = await owner.post(
            f"{prefix}/admin/directory/employees/verify",
            json={"employee_ids": [e["employee_id"] for e in awaiting]},
            headers=owner_h,
        )
        assert verified.status_code == 200, verified.text
        assert len(verified.json()["invited"]) == 5
        assert (await owner.get(f"{prefix}/admin/directory")).json()["employees_awaiting"] == 0
        again = await owner.post(
            upload,
            params={"file_name": "day1.csv", "mode": "apply"},
            content=first,
            headers=owner_h,
        )
        assert again.json()["status"] == "duplicate"

        umang_h = await _join(umang, tenant_id, prefix, email["Umang"])
        ravi_h = await _join(ravi, tenant_id, prefix, email["Ravindrakumar"])
        ashu_h = await _join(ashu, tenant_id, prefix, email["Ashutosh"])
        oscar_h = await _join(oscar, tenant_id, prefix, email["Oscar"])
        fiona_h = await _join(fiona, tenant_id, prefix, email["Fiona"])

        # Accounts that joined after the sync link to their HR records on the next run.
        relink = hr_file(suffix, staff, "Bavla ")
        assert (
            await owner.post(
                upload,
                params={"file_name": "day1b.csv", "mode": "apply"},
                content=relink,
                headers=owner_h,
            )
        ).json()["status"] == "applied"

        members = {m["email"]: m["id"] for m in (await owner.get(f"{prefix}/admin/members")).json()}
        groups = f"{prefix}/admin/configuration/approver-groups"
        oe = await owner.post(
            groups,
            json={"name": "OE Head", "member_membership_ids": [members[email["Oscar"]]]},
            headers=owner_h,
        )
        finance = await owner.post(
            groups,
            json={
                "name": "Finance Head",
                "member_membership_ids": [members[email["Fiona"]], members[owner_email]],
            },
            headers=owner_h,
        )
        assert oe.status_code == 201 and finance.status_code == 201, finance.text
        viewer_in_group = await owner.post(
            groups,
            json={"name": "Nobody", "member_membership_ids": [str(uuid.uuid4())]},
            headers=owner_h,
        )
        assert viewer_in_group.status_code == 409

        stages = [
            {
                "key": "rm",
                "name": "Reporting manager",
                "source": "dynamic",
                "relationship": "reporting_manager",
            },
            {
                "key": "hod",
                "name": "Head of department",
                "source": "dynamic",
                "relationship": "hod",
            },
            {
                "key": "oe",
                "name": "OE Head",
                "source": "group",
                "group_id": oe.json()["id"],
                "mode": "any",
            },
            {
                "key": "finance",
                "name": "Finance Head",
                "source": "group",
                "group_id": finance.json()["id"],
                "mode": "all_parallel",
            },
        ]

        # The builder's "test with an employee" explains every step.
        preview_url = f"{prefix}/admin/configuration/workflows/preview"
        for_umang = (
            await owner.post(
                preview_url, json={"stages": stages, "employee_id": "350395"}, headers=owner_h
            )
        ).json()
        assert [s["outcome"] for s in for_umang["steps"]] == ["assigned"] * 4
        assert for_umang["steps"][0]["approvers"][0]["display_name"] == "Ravindrakumar Patel"
        assert len(for_umang["steps"][3]["approvers"]) == 2
        for_ravi = (
            await owner.post(
                preview_url, json={"stages": stages, "employee_id": "303359"}, headers=owner_h
            )
        ).json()
        assert for_ravi["steps"][1]["outcome"] == "skipped"
        assert "same approver" in for_ravi["steps"][1]["note"]
        for_ashu = (
            await owner.post(
                preview_url, json={"stages": stages, "employee_id": "302992"}, headers=owner_h
            )
        ).json()
        assert [s["outcome"] for s in for_ashu["steps"][:2]] == ["skipped", "skipped"]

        workflow = (await owner.get(f"{prefix}/admin/configuration/workflows/contracts")).json()[0]
        draft = await owner.post(
            f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions",
            json={"stages": stages},
            headers=owner_h,
        )
        assert draft.status_code == 201, draft.text
        published = await owner.post(
            f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions/{draft.json()['id']}/publish",
            headers=owner_h,
        )
        assert published.status_code == 204, published.text

        catalog = (await umang.get(f"{prefix}/ideas/submission-catalog")).json()
        assert (
            catalog["approval_contract"]["stages"][0]["assignee_name"] == "Your reporting manager"
        )

        category = await owner.post(
            f"{prefix}/admin/configuration/master-data/category",
            json={"code": "safety", "name": "Safety"},
            headers=owner_h,
        )
        subcategory = await owner.post(
            f"{prefix}/admin/configuration/master-data/subcategory",
            json={"code": "ergonomics", "name": "Ergonomics", "parent_id": category.json()["id"]},
            headers=owner_h,
        )
        process_area = await owner.post(
            f"{prefix}/admin/configuration/master-data/process_area",
            json={"code": "packaging", "name": "Packaging"},
            headers=owner_h,
        )
        command = {
            "idea_type": "kaizen",
            "category_id": category.json()["id"],
            "subcategory_id": subcategory.json()["id"],
            "process_area_id": process_area.json()["id"],
            "title": "Standardise unit six checks",
            "problem_statement": "Manual checks slow every batch in unit six.",
            "business_case": "Digital checks cut waiting time.",
            "measure_name": "Changeover wait",
            "current_state": "18 minutes",
            "target_state": "8 minutes",
            "impacts": ["delivery"],
            "estimated_annual_saving": "100000",
        }
        draft_idea = await umang.post(f"{prefix}/ideas", json=command, headers=umang_h)
        assert draft_idea.status_code == 201, draft_idea.text
        idea_id = draft_idea.json()["id"]
        submitted = await umang.post(
            f"{prefix}/ideas/{idea_id}/submit", json=command, headers=umang_h
        )
        assert submitted.status_code == 200, submitted.text

        async def act(who: httpx.AsyncClient, headers: dict) -> dict:
            detail = (await who.get(f"{prefix}/ideas/{idea_id}")).json()
            mine = next(stage for stage in detail["approval_stages"] if stage["is_actionable"])
            decided = await who.post(
                f"{prefix}/ideas/{idea_id}/approvals/{mine['id']}",
                json={"decision": "approve", "comment": ""},
                headers=headers,
            )
            assert decided.status_code == 200, decided.text
            return decided.json()

        await act(ravi, ravi_h)  # RM step
        pending = [
            s
            for s in (await owner.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
            if s["status"] == "pending"
        ]
        assert [s["assignee_name"] for s in pending] == ["Ashutosh Patel"]

        # Next day HR moves Umang under a new HoD (Oscar): the pending HoD task follows.
        moved = [
            ("350395", "Umang Prajapati", "303359", "400001"),
            *staff[1:],
        ]
        day2 = await owner.post(
            upload,
            params={"file_name": "day2.csv", "mode": "apply"},
            content=hr_file(suffix, moved, "Bavla"),
            headers=owner_h,
        )
        assert day2.json()["status"] == "applied", day2.text
        assert day2.json()["summary"]["changed"] == 1
        assert day2.json()["summary"]["rerouted"] == 1
        stages_now = (await owner.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
        assert any(
            s["status"] == "reassigned" and s["assignee_name"] == "Ashutosh Patel"
            for s in stages_now
        )
        assert (await ashu.get(f"{prefix}/ideas/home-summary")).json()["approval_items"] == []

        await act(oscar, oscar_h)  # HoD step, now Oscar. The OE step is Oscar again: skipped.
        stages_now = (await owner.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
        oe_step = [s for s in stages_now if s["stage_key"] == "oe"]
        assert [s["status"] for s in oe_step] == ["skipped"]
        finance_tasks = [
            s for s in stages_now if s["stage_key"] == "finance" and s["status"] == "pending"
        ]
        assert len(finance_tasks) == 2  # parallel: both at once

        after_fiona = await act(fiona, fiona_h)
        assert after_fiona["status"] == "submitted"  # still waiting for the second approver
        after_owner = await act(owner, owner_h)
        assert after_owner["status"] == "approved"

        # Drafts are edited in place: small changes never mint a new version number.
        versions_url = f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions"
        parallel_stages = [
            stages[0],
            {**stages[2], "sla_hours": 24},
            {
                "key": "finance_any",
                "name": "Finance",
                "source": "group",
                "group_id": finance.json()["id"],
                "mode": "any",
                "parallel_with_previous": True,
            },
            {
                "key": "plant_head",
                "name": "Plant head",
                "source": "person",
                "assignee_membership_id": members[email["Ashutosh"]],
            },
        ]
        bad_fallback = await owner.post(
            versions_url,
            json={
                "stages": [
                    {
                        **stages[2],
                        "on_unresolved": "fallback_group",
                        "fallback_group_id": oe.json()["id"],
                    }
                ]
            },
            headers=owner_h,
        )
        assert bad_fallback.status_code == 422, bad_fallback.text
        new_draft = await owner.post(versions_url, json={"stages": stages}, headers=owner_h)
        assert new_draft.status_code == 201, new_draft.text
        draft_v = new_draft.json()
        second = await owner.post(versions_url, json={"stages": stages}, headers=owner_h)
        assert second.status_code == 409 and "already exists" in second.text
        edited = await owner.put(
            f"{versions_url}/{draft_v['id']}",
            json={"stages": parallel_stages, "expected_updated_at": draft_v["updated_at"]},
            headers=owner_h,
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["version"] == draft_v["version"]
        assert edited.json()["stages"][2]["parallel_with_previous"] is True
        stale = await owner.put(
            f"{versions_url}/{draft_v['id']}",
            json={"stages": parallel_stages, "expected_updated_at": draft_v["updated_at"]},
            headers=owner_h,
        )
        assert stale.status_code == 409 and "someone else" in stale.text.lower()
        listed = (await owner.get(f"{prefix}/admin/configuration/workflows/contracts")).json()[0]
        assert [v["status"] for v in listed["versions"]].count("draft") == 1
        assert len(listed["versions"]) == 3  # default v1, published v2, this draft
        live_id = next(v["id"] for v in listed["versions"] if v["status"] == "published")
        assert (await owner.delete(f"{versions_url}/{live_id}", headers=owner_h)).status_code == 409

        levels = (
            await owner.post(
                preview_url,
                json={"stages": parallel_stages, "employee_id": "350395"},
                headers=owner_h,
            )
        ).json()["steps"]
        assert [s["level"] for s in levels] == [1, 2, 2, 3]
        assert levels[3]["approvers"][0]["display_name"] == "Ashutosh Patel"

        assert (
            await owner.post(f"{versions_url}/{draft_v['id']}/publish", headers=owner_h)
        ).status_code == 204

        # Parallel steps open together; the route waits for both, then the named person.
        command_two = {**command, "title": "Parallel review of unit six"}
        idea_two = (await umang.post(f"{prefix}/ideas", json=command_two, headers=umang_h)).json()
        idea_id = idea_two["id"]
        assert (
            await umang.post(f"{prefix}/ideas/{idea_id}/submit", json=command_two, headers=umang_h)
        ).status_code == 200
        await act(ravi, ravi_h)
        detail = (await owner.get(f"{prefix}/ideas/{idea_id}")).json()
        open_keys = {s["stage_key"] for s in detail["approval_stages"] if s["status"] == "pending"}
        assert open_keys == {"oe", "finance_any"}
        assert {s["level"] for s in detail["approval_stages"] if s["stage_key"] == "oe"} == {2}
        assert (await act(oscar, oscar_h))["status"] == "submitted"  # Finance still open
        assert (await act(fiona, fiona_h))["status"] == "submitted"  # Plant head next
        pending_now = [
            s["stage_key"]
            for s in (await owner.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
            if s["status"] == "pending"
        ]
        assert pending_now == ["plant_head"]
        assert (await act(ashu, ashu_h))["status"] == "approved"

        # An approver can delegate to someone else, with a reason that both people see.
        command_three = {**command, "title": "Delegated review of unit six"}
        idea_three = (
            await umang.post(f"{prefix}/ideas", json=command_three, headers=umang_h)
        ).json()
        idea_id = idea_three["id"]
        assert (
            await umang.post(
                f"{prefix}/ideas/{idea_id}/submit", json=command_three, headers=umang_h
            )
        ).status_code == 200
        await act(ravi, ravi_h)
        oscar_task = next(
            s
            for s in (await oscar.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
            if s["is_actionable"]
        )
        delegate_url = f"{prefix}/ideas/{idea_id}/approvals/{oscar_task['id']}"
        found = (await oscar.get(f"{delegate_url}/delegates", params={"query": "patel"})).json()
        found_names = {p["display_name"] for p in found}
        assert "Ravindrakumar Patel" in found_names and "Umang Prajapati" not in found_names
        assert (
            await fiona.get(f"{delegate_url}/delegates", params={"query": "pat"})
        ).status_code == 403
        reason = "The investment is above my approval limit."
        too_short = await oscar.post(
            f"{delegate_url}/delegate",
            json={"membership_id": members[email["Ravindrakumar"]], "reason": "too high"},
            headers=oscar_h,
        )
        assert too_short.status_code == 422
        to_submitter = await oscar.post(
            f"{delegate_url}/delegate",
            json={"membership_id": members[email["Umang"]], "reason": reason},
            headers=oscar_h,
        )
        assert to_submitter.status_code == 409
        delegated = await oscar.post(
            f"{delegate_url}/delegate",
            json={"membership_id": members[email["Ravindrakumar"]], "reason": reason},
            headers=oscar_h,
        )
        assert delegated.status_code == 200, delegated.text
        oe_rows = [s for s in delegated.json()["approval_stages"] if s["stage_key"] == "oe"]
        assert {(s["assignee_name"], s["status"]) for s in oe_rows} == {
            ("Oscar Excellence", "delegated"),
            ("Ravindrakumar Patel", "pending"),
        }
        assert next(s for s in oe_rows if s["status"] == "delegated")["decision_comment"] == reason
        async with session_factory() as session, session.begin():
            await apply_tenant_to_transaction(session, tenant_id)
            request = await session.scalar(
                select(EmailDelivery)
                .where(
                    EmailDelivery.tenant_id == tenant_id,
                    EmailDelivery.recipient == email["Ravindrakumar"],
                    EmailDelivery.template_key == "approval_request",
                )
                .order_by(EmailDelivery.created_at.desc())
                .limit(1)
            )
        assert request is not None
        sent = request.template_data
        assert sent["delegated_by"] == "Oscar Excellence"
        assert sent["delegation_reason"] == reason
        ravi_task = next(
            s
            for s in (await ravi.get(f"{prefix}/ideas/{idea_id}")).json()["approval_stages"]
            if s["is_actionable"]
        )
        back = await ravi.post(
            f"{prefix}/ideas/{idea_id}/approvals/{ravi_task['id']}/delegate",
            json={"membership_id": members[email["Oscar"]], "reason": "Passing this back to you."},
            headers=ravi_h,
        )
        assert back.status_code == 409  # no passing it back
        assert (await act(ravi, ravi_h))["status"] == "submitted"
        assert (await act(fiona, fiona_h))["status"] == "submitted"
        assert (await act(ashu, ashu_h))["status"] == "approved"

        # Discarding a draft removes it; history stays.
        scratch = await owner.post(versions_url, json={"stages": stages}, headers=owner_h)
        assert scratch.status_code == 201, scratch.text
        assert (
            await owner.delete(f"{versions_url}/{scratch.json()['id']}", headers=owner_h)
        ).status_code == 204
        after_discard = (
            await owner.get(f"{prefix}/admin/configuration/workflows/contracts")
        ).json()
        assert [v["status"] for v in after_discard[0]["versions"]] == [
            "published",
            "retired",
            "retired",
        ]

        # Leavers lose access only after two consecutive absences.
        without_fiona = [row for row in moved if row[0] != "400002"]
        day3 = await owner.post(
            upload,
            params={"file_name": "day3.csv", "mode": "apply"},
            content=hr_file(suffix, without_fiona, "Bavla"),
            headers=owner_h,
        )
        assert day3.json()["summary"]["missing"] == 1 and day3.json()["summary"]["deactivated"] == 0
        assert (await fiona.get(f"{prefix}/auth/session")).status_code == 200
        day4 = await owner.post(
            upload,
            params={"file_name": "day4.csv", "mode": "apply"},
            content=hr_file(suffix, without_fiona, "Bavla HQ"),
            headers=owner_h,
        )
        assert day4.json()["summary"]["deactivated"] == 1, day4.text
        assert (await fiona.get(f"{prefix}/auth/session")).status_code == 401
        # The owner's manually created account is never touched by the sync.
        assert (await owner.get(f"{prefix}/auth/session")).status_code == 200
        _ = ashu_h
