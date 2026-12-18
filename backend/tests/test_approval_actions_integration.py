"""Conditional routes, add-approver, correction to the previous level, admin reversal and
reviewer edits, end to end against an isolated migrated database."""

import os
import uuid

import httpx
import pytest

from app.core.config import get_settings
from app.main import app
from tests.test_approval_builder_integration import _join, hr_file

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)


@pytest.mark.asyncio
async def test_conditions_corrections_added_approvers_and_reversal() -> None:
    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"actions-{suffix}"
    prefix = f"/api/v1/t/{slug}"
    owner_email = f"owner-{suffix}@example.com"
    transport = httpx.ASGITransport(app=app)

    def client() -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=transport, base_url="http://localhost")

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
                "name": f"Actions {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Actions Owner",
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
            content=hr_file(suffix, staff, "Bavla"),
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
        ravi_h = await _join(ravi, tenant_id, prefix, email["Ravindrakumar"])
        ashu_h = await _join(ashu, tenant_id, prefix, email["Ashutosh"])
        oscar_h = await _join(oscar, tenant_id, prefix, email["Oscar"])
        fiona_h = await _join(fiona, tenant_id, prefix, email["Fiona"])
        await owner.post(
            upload,
            params={"file_name": "hr2.csv", "mode": "apply"},
            content=hr_file(suffix, staff, "Bavla "),
            headers=owner_h,
        )
        members = {m["email"]: m["id"] for m in (await owner.get(f"{prefix}/admin/members")).json()}
        groups = f"{prefix}/admin/configuration/approver-groups"
        oe = await owner.post(
            groups,
            json={"name": "OE Head", "member_membership_ids": [members[email["Oscar"]]]},
            headers=owner_h,
        )
        finance = await owner.post(
            groups,
            json={"name": "Finance Head", "member_membership_ids": [members[email["Fiona"]]]},
            headers=owner_h,
        )
        stages = [
            {"key": "rm", "name": "RM", "source": "dynamic", "relationship": "reporting_manager"},
            {"key": "hod", "name": "HoD", "source": "dynamic", "relationship": "hod"},
            {"key": "oe", "name": "OE", "source": "group", "group_id": oe.json()["id"]},
            {
                "key": "finance",
                "name": "Finance",
                "source": "group",
                "group_id": finance.json()["id"],
            },
        ]
        is_project = {
            "type": "condition",
            "key": "c_project",
            "name": "Is it a project?",
            "rules": [{"field": "idea_type", "values": ["project"]}],
            "yes": [{"type": "step", "key": "finance"}],
            "no": [],
        }
        flow = [
            {"type": "step", "key": "rm"},
            {"type": "step", "key": "hod"},
            {"type": "step", "key": "oe"},
            is_project,
        ]

        # A flow that drops a step, or names one twice, is refused.
        versions_url = None
        workflow = (await owner.get(f"{prefix}/admin/configuration/workflows/contracts")).json()[0]
        versions_url = f"{prefix}/admin/configuration/workflows/{workflow['id']}/versions"
        bad = await owner.post(
            versions_url, json={"stages": stages, "flow": flow[:3]}, headers=owner_h
        )
        assert bad.status_code == 422, bad.text

        # The builder's test run shows the route for a sample idea.
        preview_url = f"{prefix}/admin/configuration/workflows/preview"
        for idea_type, expected in (("kaizen", "not_on_route"), ("project", "assigned")):
            preview = await owner.post(
                preview_url,
                json={
                    "stages": stages,
                    "flow": flow,
                    "employee_id": "350395",
                    "idea": {"idea_type": idea_type},
                },
                headers=owner_h,
            )
            assert preview.status_code == 200, preview.text
            assert preview.json()["steps"][3]["outcome"] == expected

        draft = await owner.post(
            versions_url, json={"stages": stages, "flow": flow}, headers=owner_h
        )
        assert draft.status_code == 201, draft.text
        assert draft.json()["flow"][3]["type"] == "condition"
        published = await owner.post(
            f"{versions_url}/{draft.json()['id']}/publish", headers=owner_h
        )
        assert published.status_code == 204, published.text
        catalog = (await umang.get(f"{prefix}/ideas/submission-catalog")).json()
        assert catalog["approval_contract"]["flow"][3]["key"] == "c_project"

        category = await owner.post(
            f"{prefix}/admin/configuration/master-data/category",
            json={"code": "spd", "name": "Speed", "guidance": {"pillar": "delivery"}},
            headers=owner_h,
        )
        assert category.status_code == 201, category.text
        sub = await owner.post(
            f"{prefix}/admin/configuration/master-data/subcategory",
            json={"code": "flow", "name": "Flow", "parent_id": category.json()["id"]},
            headers=owner_h,
        )
        base = {
            "category_id": category.json()["id"],
            "subcategory_id": sub.json()["id"],
            "problem_statement": "Manual checks slow every batch in unit six.",
            "business_case": "Digital checks cut waiting time.",
            "measure_name": "Changeover wait",
            "current_state": "18 minutes",
            "target_state": "8 minutes",
            "impacts": ["delivery"],
            "estimated_annual_saving": "100000",
        }

        async def submit(command: dict) -> str:
            created = await umang.post(f"{prefix}/ideas", json=command, headers=umang_h)
            assert created.status_code == 201, created.text
            idea_id = created.json()["id"]
            sent = await umang.post(
                f"{prefix}/ideas/{idea_id}/submit", json=command, headers=umang_h
            )
            assert sent.status_code == 200, sent.text
            return idea_id

        async def detail(who: httpx.AsyncClient, idea_id: str) -> dict:
            got = await who.get(f"{prefix}/ideas/{idea_id}")
            assert got.status_code == 200, got.text
            return got.json()

        async def act(who, headers, idea_id, decision="approve", comment="") -> dict:
            mine = next(
                s for s in (await detail(who, idea_id))["approval_stages"] if s["is_actionable"]
            )
            decided = await who.post(
                f"{prefix}/ideas/{idea_id}/approvals/{mine['id']}",
                json={"decision": decision, "comment": comment},
                headers=headers,
            )
            assert decided.status_code == 200, decided.text
            return decided.json()

        def pending(record: dict) -> list[tuple[str, str]]:
            return [
                (s["stage_key"], s["assignee_name"])
                for s in record["approval_stages"]
                if s["status"] == "pending"
            ]

        # --- Kaizen: no Finance step on its route.
        kaizen = {**base, "idea_type": "kaizen", "title": "Kaizen for unit six checks"}
        k_id = await submit(kaizen)
        assert {s["stage_key"] for s in (await detail(owner, k_id))["approval_stages"]} == {
            "rm",
            "hod",
            "oe",
        }
        await act(ravi, ravi_h, k_id)

        # The HoD asks for a correction: it goes back to the RM, not the submitter.
        corrected = await act(
            ashu, ashu_h, k_id, "needs_correction", "Please add the baseline data for last quarter."
        )
        assert corrected["status"] == "submitted"
        returned = await detail(ravi, k_id)
        assert pending(returned) == [("rm", "Ravindrakumar Patel")]
        assert (
            next(s for s in returned["approval_stages"] if s["is_actionable"])["origin"]
            == "returned"
        )

        # Approvers on the route (and the submitter's HoD) can edit while it is in approval.
        assert returned["can_review_edit"] is True
        assert (await detail(ashu, k_id))["can_review_edit"] is True
        # Later approvers see the idea only once their step opens; others cannot edit.
        assert (await fiona.get(f"{prefix}/ideas/{k_id}")).status_code == 403
        editable = await ravi.get(f"{prefix}/ideas/{k_id}/edit")
        assert editable.status_code == 200, editable.text
        assert editable.json()["edit_mode"] == "reviewer"
        edited = await ravi.put(
            f"{prefix}/ideas/{k_id}/review-edit",
            json={**kaizen, "current_state": "18 minutes (baseline Q2)"},
            headers=ravi_h,
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["current_state"] == "18 minutes (baseline Q2)"
        stranger = await umang.put(
            f"{prefix}/ideas/{k_id}/review-edit", json=kaizen, headers=umang_h
        )
        assert stranger.status_code in (403, 404, 409), stranger.text

        # The RM approves again; the HoD's level re-opens.
        assert (await act(ravi, ravi_h, k_id))["status"] == "submitted"
        assert pending(await detail(owner, k_id)) == [("hod", "Ashutosh Patel")]
        await act(ashu, ashu_h, k_id)

        # OE adds Finance as an extra approver: both must approve the step.
        oscar_task = next(
            s for s in (await detail(oscar, k_id))["approval_stages"] if s["is_actionable"]
        )
        added = await oscar.post(
            f"{prefix}/ideas/{k_id}/approvals/{oscar_task['id']}/add-approver",
            json={
                "membership_id": members[email["Fiona"]],
                "reason": "Needs a cost view before OE signs off.",
            },
            headers=oscar_h,
        )
        assert added.status_code == 200, added.text
        assert sorted(pending(added.json())) == [
            ("oe", "Fiona Finance"),
            ("oe", "Oscar Excellence"),
        ]
        assert (await act(oscar, oscar_h, k_id))["status"] == "submitted"
        assert (await act(fiona, fiona_h, k_id))["status"] == "approved"

        # A final approval stays reversible until the charter is submitted. Reversing it takes
        # the not-yet-started project away and keeps the draft charter for re-approval.
        approved = await detail(owner, k_id)
        assert approved["project_id"] and approved["charter"]
        charter_id = approved["charter"]["id"]
        fiona_row = next(
            s
            for s in approved["approval_stages"]
            if s["assignee_name"] == "Fiona Finance" and s["status"] == "approve"
        )
        assert fiona_row["is_reversible"] is True
        undone = await owner.post(
            f"{prefix}/ideas/{k_id}/approvals/{fiona_row['id']}/reverse",
            json={"reason": "Fiona approved the wrong idea by mistake."},
            headers=owner_h,
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["status"] == "submitted"
        assert undone.json()["project_id"] is None
        assert ("oe", "Fiona Finance") in pending(undone.json())
        assert ("oe", "Oscar Excellence") not in pending(undone.json())
        reapproved = await act(fiona, fiona_h, k_id)
        assert reapproved["status"] == "approved"
        again = await detail(owner, k_id)
        assert again["project_id"] and again["charter"]["id"] == charter_id

        # --- Project: Finance is on the route.
        project = {
            **base,
            "idea_type": "project",
            "project_category": "non_capex",
            "title": "Project to digitise unit six",
        }
        p_id = await submit(project)
        assert "finance" in {s["stage_key"] for s in (await detail(owner, p_id))["approval_stages"]}
        await act(ravi, ravi_h, p_id)
        await act(ashu, ashu_h, p_id)
        rows = (await detail(owner, p_id))["approval_stages"]
        hod_row = next(s for s in rows if s["stage_key"] == "hod" and s["status"] == "approve")
        assert hod_row["is_reversible"] is True
        reverse_url = f"{prefix}/ideas/{p_id}/approvals/{hod_row['id']}/reverse"
        reason = "HoD asked to revisit the decision by email."
        assert (
            await ravi.post(reverse_url, json={"reason": reason}, headers=ravi_h)
        ).status_code == 403
        reversed_ = await owner.post(reverse_url, json={"reason": reason}, headers=owner_h)
        assert reversed_.status_code == 200, reversed_.text
        after = reversed_.json()
        assert after["status"] == "submitted"
        assert pending(after) == [("hod", "Ashutosh Patel")]
        assert any(
            s["status"] == "reversed" and s["stage_key"] == "hod" for s in after["approval_stages"]
        )
        assert not any(
            s["stage_key"] == "oe" and s["status"] == "pending" for s in after["approval_stages"]
        )

        # Reject, then reverse the rejection: the idea is back in approval.
        rejected = await act(ashu, ashu_h, p_id, "reject", "Not this quarter, sorry.")
        assert rejected["status"] == "rejected"
        rej = next(s for s in rejected["approval_stages"] if s["status"] == "reject")
        undone = await owner.post(
            f"{prefix}/ideas/{p_id}/approvals/{rej['id']}/reverse",
            json={"reason": "Rejected by mistake, per the HoD."},
            headers=owner_h,
        )
        assert undone.status_code == 200, undone.text
        assert undone.json()["status"] == "submitted"
        await act(ashu, ashu_h, p_id)
        await act(oscar, oscar_h, p_id)
        assert (await act(fiona, fiona_h, p_id))["status"] == "approved"

        # --- "All, in sequence": reversal keeps every approver and the order.
        trio = await owner.post(
            groups,
            json={
                "name": "Plant board",
                "member_membership_ids": [
                    members[email["Oscar"]],
                    members[email["Fiona"]],
                    members[email["Ashutosh"]],
                ],
            },
            headers=owner_h,
        )
        assert trio.status_code == 201, trio.text
        board = [
            {
                "key": "board",
                "name": "Board",
                "source": "group",
                "group_id": trio.json()["id"],
                "mode": "all_sequential",
                "skip_if_same_as_previous": False,
            }
        ]
        draft = await owner.post(
            versions_url,
            json={"stages": board, "flow": [{"type": "step", "key": "board"}]},
            headers=owner_h,
        )
        assert draft.status_code == 201, draft.text
        published = await owner.post(
            f"{versions_url}/{draft.json()['id']}/publish", headers=owner_h
        )
        assert published.status_code == 204, published.text
        people = {
            "Oscar Excellence": (oscar, oscar_h),
            "Fiona Finance": (fiona, fiona_h),
            "Ashutosh Patel": (ashu, ashu_h),
        }
        s_id = await submit({**kaizen, "title": "Kaizen for the board"})

        def board_rows(record: dict) -> list[dict]:
            return [s for s in record["approval_stages"] if s["stage_key"] == "board"]

        order = [
            s["assignee_name"]
            for s in sorted(board_rows(await detail(owner, s_id)), key=lambda s: s["id"])
        ]
        first = pending(await detail(owner, s_id))[0][1]
        await act(*people[first], s_id)
        second = pending(await detail(owner, s_id))[0][1]
        third = next(name for name in people if name not in (first, second))
        assert sorted(order) == sorted(people)

        # Reversing the first approval asks the first approver again, the second waits.
        state = await detail(owner, s_id)
        first_row = next(s for s in board_rows(state) if s["status"] == "approve")
        back = await owner.post(
            f"{prefix}/ideas/{s_id}/approvals/{first_row['id']}/reverse",
            json={"reason": "Approved before the site visit by mistake."},
            headers=owner_h,
        )
        assert back.status_code == 200, back.text
        assert pending(back.json()) == [("board", first)]
        await act(*people[first], s_id)
        assert pending(await detail(owner, s_id)) == [("board", second)]

        # The second rejects (the third is closed); reversing it brings the third back too.
        rejected = await act(*people[second], s_id, "reject", "Not convinced by the numbers.")
        assert rejected["status"] == "rejected"
        rej = next(s for s in board_rows(rejected) if s["status"] == "reject")
        undone = await owner.post(
            f"{prefix}/ideas/{s_id}/approvals/{rej['id']}/reverse",
            json={"reason": "Rejected the wrong idea by mistake."},
            headers=owner_h,
        )
        assert undone.status_code == 200, undone.text
        assert pending(undone.json()) == [("board", second)]
        assert (await act(*people[second], s_id))["status"] == "submitted"
        assert pending(await detail(owner, s_id)) == [("board", third)]
        assert (await act(*people[third], s_id))["status"] == "approved"
