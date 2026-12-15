"""Sites that HR reports as several cost centres: HR names, patterns and grouping."""

import os
import uuid
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.org import site_matcher
from app.domains.configuration.schemas import ConfigurationItemUpdate
from app.domains.configuration.site_groups import _replace_sites
from app.main import app


def _site(name: str, hr_names: list[str] | None = None, **extra: object) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.uuid4(),
        kind="site",
        name=name,
        code=name.casefold().replace(" ", "_"),
        is_active=extra.get("is_active", True),
        guidance=extra.get("guidance", {}),
        hr_names=hr_names or [],
    )


def test_exact_names_win_then_the_most_specific_pattern() -> None:
    neou = _site("Neou", ["neou_*", "NEOU Plant"])
    neou_rd = _site("Neou R&D", ["neou_19*"])
    bavla = _site("Bavla", ["neou_1300"])  # an exact name beats any pattern
    grouped = _site("neou_1400", guidance={"merged_into": str(neou.id)}, is_active=False)
    matcher = site_matcher([neou, neou_rd, bavla, grouped], active_only=False)
    assert matcher.match("neou_2100") == neou.id
    assert matcher.match("  NEOU_1500 ") == neou.id
    assert matcher.match("neou_1950") == neou_rd.id
    assert matcher.match("neou_1300") == bavla.id
    assert matcher.match("neou   plant") == neou.id
    assert matcher.match("neou_1400") == neou.id  # the grouped site matches nothing itself
    assert matcher.match("Ahmedabad") is None
    assert matcher.match("") is None


def test_inactive_sites_lose_to_active_ones_and_can_be_left_out() -> None:
    old = _site("Neou", is_active=False)
    new = _site("Neou New", ["neou"])
    assert site_matcher([old, new], active_only=False).match("neou") == new.id
    assert site_matcher([old], active_only=True).match("neou") is None


def test_hr_names_are_cleaned_and_checked() -> None:
    update_ = ConfigurationItemUpdate(hr_names=["  neou_1300 ", "NEOU_1300", "neou_*", ""])
    assert update_.hr_names == ["neou_1300", "neou_*"]
    for bad in (["*"], ["**?"], ["neou_[12]*"], ["x" * 161]):
        with pytest.raises(ValidationError):
            ConfigurationItemUpdate(hr_names=bad)


def test_site_conditions_are_pointed_at_the_target() -> None:
    old_a, old_b, target, other = (str(uuid.uuid4()) for _ in range(4))
    flow = [
        {"type": "step", "key": "rm"},
        {
            "type": "condition",
            "rules": [
                {"field": "site_id", "operator": "is_any_of", "values": [old_a, other]},
                {"field": "idea_type", "operator": "is_any_of", "values": [old_a]},
            ],
            "yes": [
                {
                    "type": "condition",
                    "rules": [
                        {"field": "site_id", "operator": "is_none_of", "values": [old_b, target]}
                    ],
                    "yes": [],
                    "no": [],
                }
            ],
            "no": [],
        },
    ]
    mapping = {old_a: target, old_b: target}
    assert _replace_sites(flow, mapping) is True
    assert flow[1]["rules"][0]["values"] == [target, other]
    assert flow[1]["rules"][1]["values"] == [old_a]  # only site rules change
    assert flow[1]["yes"][0]["rules"][0]["values"] == [target]  # no duplicate
    assert _replace_sites(flow, mapping) is False


HR_HEADER = (
    "Username,First Name,Middle Name,Last Name,Location  Name,Department Name,"
    "Sub-Department Name,Business  Email Information Email Address,Manager User Sys ID,"
    "Manager,HOD  Job Relationships User ID,HOD  Job Relationships Name"
)


@pytest.mark.skipif(
    os.getenv("RUN_DATABASE_INTEGRATION") != "1",
    reason="requires an isolated migrated PostgreSQL database",
)
@pytest.mark.asyncio
async def test_cost_centres_grouped_into_one_site() -> None:
    from app.domains.configuration.models import ConfigurationItem, WorkflowVersion
    from app.domains.directory.org_sync import apply_hr_profiles
    from app.domains.ideas.models import Idea
    from app.domains.identity.models import Membership
    from tests.test_approval_builder_integration import _join

    settings = get_settings()
    suffix = uuid.uuid4().hex[:8]
    slug = f"sites-{suffix}"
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
                "name": f"Sites {suffix}",
                "first_admin_email": owner_email,
                "first_admin_name": "Sites Owner",
            },
            headers={"X-CSRF-Token": platform.cookies.get(settings.csrf_cookie_name) or ""},
        )
        assert provisioned.status_code == 201, provisioned.text
        tenant_id = uuid.UUID(provisioned.json()["id"])

    master = f"{prefix}/admin/configuration/master-data"
    async with client() as owner:
        h = await _join(owner, tenant_id, prefix, owner_email)

        def hr(rows: list[tuple[str, str]]) -> bytes:
            lines = [HR_HEADER] + [
                f"{employee_id},P{employee_id},,Q,{location},Production,Unit,"
                f"p{employee_id}-{suffix}@example.com,,,,"
                for employee_id, location in rows
            ]
            return "\n".join(lines).encode()

        first = await owner.post(
            f"{prefix}/admin/directory/upload",
            params={"file_name": "hr-1.csv", "mode": "apply"},
            content=hr([("501", "neou_1300"), ("502", "neou_1400"), ("503", "Bavla")]),
            headers=h,
        )
        assert first.json()["status"] == "applied", first.text
        sites = {item["name"]: item for item in (await owner.get(f"{master}/site")).json()}
        assert {"neou_1300", "neou_1400", "Bavla"} <= set(sites)
        assert sites["neou_1300"]["hr_names"] == ["neou_1300"]

        # The admin makes the real site and claims the cost centres by pattern.
        clash = await owner.post(
            f"{master}/site",
            json={"code": "neou", "name": "Neou", "hr_names": ["neou_1300"]},
            headers=h,
        )
        assert clash.status_code == 409 and "Group that site" in clash.json()["detail"]
        created = await owner.post(
            f"{master}/site",
            json={"code": "neou", "name": "Neou", "hr_names": ["neou_*", "NEOU-*"]},
            headers=h,
        )
        assert created.status_code == 201, created.text
        neou = created.json()
        same_pattern = await owner.patch(
            f"{master}/site/{sites['Bavla']['id']}", json={"hr_names": ["neou_*"]}, headers=h
        )
        assert same_pattern.status_code == 409

        # Something sits on the old cost-centre sites: a person, an idea, a workflow rule.
        old_1300, old_1400 = sites["neou_1300"]["id"], sites["neou_1400"]["id"]
        draft = await owner.post(
            f"{prefix}/ideas", json={"title": "Faster changeover", "site_id": old_1300}, headers=h
        )
        assert draft.status_code in (200, 201), draft.text
        async with session_factory() as db, db.begin():
            await apply_tenant_to_transaction(db, tenant_id)
            await db.execute(
                update(Idea)
                .where(Idea.id == uuid.UUID(draft.json()["id"]))
                .values(site_id=uuid.UUID(old_1300))
            )
            version = await db.scalar(
                select(WorkflowVersion).where(WorkflowVersion.tenant_id == tenant_id).limit(1)
            )
            assert version is not None
            version.flow = [
                {
                    "type": "condition",
                    "key": "at_neou",
                    "name": "At Neou?",
                    "match": "all",
                    "rules": [{"field": "site_id", "operator": "is_any_of", "values": [old_1400]}],
                    "yes": [],
                    "no": [],
                }
            ]
            version_id = version.id

        body = {"site_ids": [old_1300, old_1400]}
        preview = await owner.post(f"{master}/site/{neou['id']}/group", json=body, headers=h)
        assert preview.status_code == 200, preview.text
        counted = preview.json()
        assert counted["applied"] is False and counted["ideas"] == 1
        assert counted["workflow_versions"] == 1
        assert set(counted["hr_names_added"]) == {"neou_1300", "neou_1400"}
        assert {item["name"] for item in (await owner.get(f"{master}/site")).json()} >= {
            "neou_1300"
        }  # a preview changes nothing

        applied = await owner.post(
            f"{master}/site/{neou['id']}/group", params={"mode": "apply"}, json=body, headers=h
        )
        assert applied.json()["applied"] is True, applied.text
        listed = {item["name"]: item for item in (await owner.get(f"{master}/site")).json()}
        assert listed["neou_1300"]["is_active"] is False
        assert listed["neou_1300"]["guidance"]["merged_into"] == neou["id"]
        assert listed["Neou"]["hr_names"] == ["neou_*", "NEOU-*", "neou_1300", "neou_1400"]
        again = await owner.post(f"{master}/site/{neou['id']}/group", json=body, headers=h)
        assert again.status_code == 409
        revived = await owner.patch(
            f"{master}/site/{old_1300}", json={"is_active": True}, headers=h
        )
        assert revived.status_code == 409 and "grouped into Neou" in revived.json()["detail"]

        async with session_factory() as db, db.begin():
            await apply_tenant_to_transaction(db, tenant_id)
            idea = await db.get(Idea, uuid.UUID(draft.json()["id"]))
            assert idea is not None and str(idea.site_id) == neou["id"]
            version = await db.get(WorkflowVersion, version_id)
            assert version is not None
            assert version.flow[0]["rules"][0]["values"] == [neou["id"]]

        # A new cost centre joins Neou by pattern; no new site appears.
        second = await owner.post(
            f"{prefix}/admin/directory/upload",
            params={"file_name": "hr-2.csv", "mode": "apply", "force": "true"},
            content=hr(
                [
                    ("501", "neou_1300"),
                    ("502", "neou_1400"),
                    ("503", "Bavla"),
                    ("504", "NEOU_2100"),
                    ("505", "neou-77"),
                ]
            ),
            headers=h,
        )
        assert second.json()["status"] == "applied", second.text
        names = {item["name"] for item in (await owner.get(f"{master}/site")).json()}
        assert not {"NEOU_2100", "neou-77"} & names
        async with session_factory() as db, db.begin():
            await apply_tenant_to_transaction(db, tenant_id)
            await apply_hr_profiles(db, tenant_id)
            sites_now = (
                await db.scalars(
                    select(ConfigurationItem).where(
                        ConfigurationItem.tenant_id == tenant_id,
                        ConfigurationItem.kind == "site",
                    )
                )
            ).all()
            assert sum(1 for item in sites_now if item.is_active and "neou" in item.code) == 1
            assert (
                await db.scalar(
                    select(Membership.id).where(
                        Membership.tenant_id == tenant_id,
                        Membership.site_id == uuid.UUID(old_1300),
                    )
                )
                is None
            )
