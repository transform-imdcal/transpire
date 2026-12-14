"""Add a 100-person fake organisation to a development workspace, for testing approvals.

Development only and idempotent: run it again to reset everyone's password, roles and HR
record. Same conventions as ``seed_test_users.py``: one shared password
(``DEV_TEST_USER_PASSWORD`` or the default below) and emails on the reserved
``transpire.example.com`` domain, so nothing reaches a real inbox.

The organisation (employee IDs T7001-T7100):

* Leadership: MD, CEO, COO, CFO, CTO, CHRO
* 5 VPs: Manufacturing, Supply Chain, Quality, Technology, Finance
* 2 OE Heads (Bavla plant, Corporate), each with an OE engineer
* 15 Heads of Department, each with a manager and 2-3 staff

Every row carries a reporting manager and a head of department, so dynamic RM/HoD steps
route through the whole chain. The job title is stored in the HR "Sub-Department" column.

    .venv/bin/python scripts/seed_test_org.py                  # the DEV_TENANT_SLUG workspace
    .venv/bin/python scripts/seed_test_org.py --tenant other   # another workspace
"""

import argparse
import asyncio
import hashlib
import os
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, insert, select

from app.core.config import get_settings
from app.core.database import session_factory
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.models import ApproverGroup
from app.domains.directory.models import DirectoryEmployee, DirectorySource
from app.domains.directory.sync import ensure_primary_source
from app.domains.identity.access import CONTRIBUTOR, VIEWER, WORKSPACE_ROLES
from app.domains.identity.models import Membership, MembershipStatus, Role, User, membership_roles
from app.domains.identity.services import hash_password
from app.domains.tenants.models import Tenant

DEFAULT_PASSWORD = "Transpire-Test#2026"
DOMAIN = "transpire.example.com"
PLANT, CORPORATE = "Bavla", "Ahmedabad"


@dataclass(frozen=True)
class Person:
    employee_id: str
    first: str
    last: str
    title: str
    department: str
    location: str
    manager: str | None
    hod: str | None
    role: str = CONTRIBUTOR

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def email(self) -> str:
        return f"{self.first}.{self.last}@{DOMAIN}".lower()


# 100 unique names, none shared with seed_test_users.py.
NAMES = """
Rajesh Malhotra|Meera Krishnan|Anil Bhatt|Farah Siddiqui|Karthik Subramanian|Shalini Gupta
Manoj Pillai|Ritu Saxena|Harish Menon|Swati Kulkarni|Gaurav Chawla|Lakshmi Raman|Sanjay Patel
Pooja Agarwal|Rohit Bansal|Divya Reddy|Amit Trivedi|Nisha Chopra|Vivek Shah|Sneha Banerjee
Ashok Yadav|Komal Jain|Prakash Shetty|Ayesha Khan|Nitin Joshi|Bhavna Thakur|Suresh Gowda
Tanvi Deshpande|Mahesh Kumar|Isha Arora|Ramesh Choudhary|Preeti Mishra|Sameer Kulkarni
Jyoti Pandey|Dinesh Rathod|Aarti Sinha|Kunal Mehra|Rekha Nair|Hemant Dave|Sapna Bhatia
Yogesh Parmar|Madhuri Patil|Pankaj Tiwari|Gita Hegde|Abhishek Soni|Neelam Rawat|Varun Kohli
Shweta Ghosh|Tarun Vyas|Anjali Bose|Siddharth Rana|Mitali Das|Rakesh Solanki|Payal Shukla
Ajay Chauhan|Rina Mukherjee|Vinod Prajapati|Kirti Bhatt|Alok Dubey|Sunita Rao|Naveen Reddy
Heena Qureshi|Jatin Modi|Trupti Sawant|Mohit Goel|Archana Iyer|Chetan Desai|Smita Jadhav
Arvind Menon|Usha Pillai|Bharat Panchal|Leena Fernandes|Kishore Naidu|Rashmi Kamath
Sachin Pawar|Monika Sethi|Girish Bhat|Namrata Sood|Vijay Chandra|Ankita Mathur|Lalit Ahuja
Seema Rastogi|Uday Kulkarni|Pallavi Ranade|Hitesh Shah|Nandini Rao|Om Prakash|Ritika Jain
Devendra Singh|Kavya Menon|Manish Agarwal|Sheetal Wagh|Rajiv Bhalla|Asha Raghavan
Ketan Mistry|Vandana Pathak|Imran Sheikh|Lata Mangal|Tushar Kale|Geeta Venkatesh
"""

# (department, location, VP or leader the HoD reports to, staff under the manager)
DEPARTMENTS = (
    ("Production", PLANT, "vp_mfg", 4),
    ("Maintenance", PLANT, "vp_mfg", 4),
    ("Utilities", PLANT, "vp_mfg", 3),
    ("EHS", PLANT, "vp_mfg", 3),
    ("Procurement", CORPORATE, "vp_sc", 3),
    ("Stores & Logistics", PLANT, "vp_sc", 4),
    ("Production Planning", PLANT, "vp_sc", 3),
    ("Quality Control", PLANT, "vp_quality", 4),
    ("Quality Assurance", PLANT, "vp_quality", 4),
    ("Regulatory Affairs", CORPORATE, "vp_quality", 3),
    ("IT", CORPORATE, "vp_tech", 4),
    ("Engineering Projects", PLANT, "vp_tech", 4),
    ("R&D", CORPORATE, "vp_tech", 4),
    ("Finance", CORPORATE, "vp_fin", 4),
    ("Human Resources", CORPORATE, "chro", 4),
)


def build_people() -> tuple[list[Person], dict[str, str]]:
    names = [n.strip().split(" ", 1) for n in NAMES.replace("\n", "|").split("|") if n.strip()]
    pool = iter(names)
    people: list[Person] = []
    keys: dict[str, str] = {}

    def add(key, title, department, location, manager, hod, role=CONTRIBUTOR):
        first, last = next(pool)
        person = Person(
            f"T{7001 + len(people)}",
            first,
            last,
            title,
            department,
            location,
            keys.get(manager),
            keys.get(hod),
            role,
        )
        people.append(person)
        if key:
            keys[key] = person.employee_id
        return person

    # Leadership. The MD is at the top; the CEO reports to the MD.
    add("md", "Managing Director", "Leadership", CORPORATE, None, None)
    add("ceo", "Chief Executive Officer", "Leadership", CORPORATE, "md", None)
    add("coo", "Chief Operating Officer", "Leadership", CORPORATE, "ceo", None)
    add("cfo", "Chief Financial Officer", "Leadership", CORPORATE, "ceo", None)
    add("cto", "Chief Technology Officer", "Leadership", CORPORATE, "ceo", None)
    add("chro", "Chief Human Resources Officer", "Leadership", CORPORATE, "ceo", None)

    # VPs report to a CXO.
    add("vp_mfg", "VP Manufacturing", "Manufacturing", PLANT, "coo", None)
    add("vp_sc", "VP Supply Chain", "Supply Chain", CORPORATE, "coo", None)
    add("vp_quality", "VP Quality", "Quality", PLANT, "ceo", None)
    add("vp_tech", "VP Technology", "Technology", CORPORATE, "cto", None)
    add("vp_fin", "VP Finance", "Finance", CORPORATE, "cfo", None)

    # OE Heads report to the COO and head the Operational Excellence department.
    add("oe_plant", "OE Head - Bavla Plant", "Operational Excellence", PLANT, "coo", None)
    add("oe_corp", "OE Head - Corporate", "Operational Excellence", CORPORATE, "coo", None)

    # 15 HoDs, then a manager and staff under each.
    for index, (dept, location, boss, _) in enumerate(DEPARTMENTS):
        add(f"hod{index}", f"Head of {dept}", dept, location, boss, None)
    for index, (dept, location, _, staff) in enumerate(DEPARTMENTS):
        hod = f"hod{index}"
        add(f"mgr{index}", f"{dept} Manager", dept, location, hod, hod)
        for n in range(staff):
            # The last staff member of every fifth department is a Viewer.
            role = VIEWER if index % 5 == 0 and n == staff - 1 else CONTRIBUTOR
            title = "Executive" if n else "Senior Executive"
            add(None, f"{dept} {title}", dept, location, f"mgr{index}", hod, role)

    # OE engineers fill the last two places.
    add(None, "OE Engineer", "Operational Excellence", PLANT, "oe_plant", "oe_plant")
    add(None, "OE Engineer", "Operational Excellence", CORPORATE, "oe_corp", "oe_corp")

    assert len(people) == 100, len(people)
    assert len({p.email for p in people}) == 100
    return people, keys


async def seed(tenant_slug: str) -> None:
    settings = get_settings()
    if settings.environment.casefold() == "production":
        raise RuntimeError("Test users are never seeded in production.")
    password = os.environ.get("DEV_TEST_USER_PASSWORD") or DEFAULT_PASSWORD
    if len(password) < 12:
        raise RuntimeError("DEV_TEST_USER_PASSWORD must contain at least 12 characters.")
    password_hash = hash_password(password)
    now = datetime.now(UTC)
    people, keys = build_people()
    names = {person.employee_id: person.name for person in people}
    groups = {
        "Leadership Team": [keys[k] for k in ("md", "ceo", "coo", "cfo", "cto", "chro")],
        "Vice Presidents": [
            keys[k] for k in ("vp_mfg", "vp_sc", "vp_quality", "vp_tech", "vp_fin")
        ],
        "OE Heads": [keys["oe_plant"], keys["oe_corp"]],
        "Heads of Department": [keys[f"hod{i}"] for i in range(len(DEPARTMENTS))],
    }

    async with session_factory() as session, session.begin():
        tenant = await session.scalar(select(Tenant).where(Tenant.slug == tenant_slug))
        if tenant is None:
            raise RuntimeError(
                f"No workspace '{tenant_slug}'. Run scripts/seed_development.py first."
            )
        await apply_tenant_to_transaction(session, tenant.id)

        roles = {
            role.key: role
            for role in (
                await session.scalars(select(Role).where(Role.tenant_id == tenant.id))
            ).all()
        }
        missing = [r.key for r in WORKSPACE_ROLES if r.key not in roles]
        if missing:
            raise RuntimeError(f"Workspace roles missing ({', '.join(missing)}): seed it first.")

        source = await session.scalar(
            select(DirectorySource).where(
                DirectorySource.tenant_id == tenant.id, DirectorySource.is_primary.is_(True)
            )
        ) or await ensure_primary_source(session, tenant.id)

        memberships: dict[str, Membership] = {}
        for person in people:
            user = await session.scalar(select(User).where(User.email == person.email))
            if user is None:
                user = User(email=person.email, display_name=person.name, password_hash="")
                session.add(user)
                await session.flush()
            user.display_name = person.name
            user.password_hash = password_hash
            user.failed_sign_in_attempts = 0
            user.locked_until = None

            membership = await session.scalar(
                select(Membership).where(
                    Membership.tenant_id == tenant.id, Membership.user_id == user.id
                )
            )
            if membership is None:
                membership = Membership(
                    tenant_id=tenant.id, user_id=user.id, status=MembershipStatus.ACTIVE
                )
                session.add(membership)
                await session.flush()
            membership.status = MembershipStatus.ACTIVE
            membership.failed_sign_in_attempts = 0
            membership.locked_until = None
            await session.execute(
                delete(membership_roles).where(membership_roles.c.membership_id == membership.id)
            )
            await session.execute(
                insert(membership_roles).values(
                    membership_id=membership.id, role_id=roles[person.role].id
                )
            )
            memberships[person.employee_id] = membership

            employee = await session.scalar(
                select(DirectoryEmployee).where(
                    DirectoryEmployee.tenant_id == tenant.id,
                    DirectoryEmployee.employee_id == person.employee_id,
                )
            )
            if employee is None:
                employee = DirectoryEmployee(
                    tenant_id=tenant.id, employee_id=person.employee_id, row_hash=""
                )
                session.add(employee)
            employee.first_name, employee.last_name = person.first, person.last
            employee.display_name = person.name
            employee.email = person.email
            employee.location = person.location
            employee.department = person.department
            employee.sub_department = person.title
            employee.manager_employee_id = person.manager
            employee.hod_employee_id = person.hod
            employee.manager_name = names.get(person.manager or "", "")
            employee.hod_name = names.get(person.hod or "", "")
            employee.source_id = source.id
            employee.status = "active"
            employee.missing_runs = 0
            employee.user_id = user.id
            employee.last_seen_at = now
            employee.access_review = "approved"
            employee.reviewed_at = now
            employee.row_hash = hashlib.sha256(f"{person}".encode()).hexdigest()

        for name, employee_ids in groups.items():
            group = await session.scalar(
                select(ApproverGroup).where(
                    ApproverGroup.tenant_id == tenant.id, ApproverGroup.name == name
                )
            )
            if group is None:
                group = ApproverGroup(tenant_id=tenant.id, name=name, purpose="approval")
                session.add(group)
            group.member_membership_ids = [str(memberships[e].id) for e in employee_ids]
            group.is_active = True

    print(f"{len(people)} people are ready in '{tenant_slug}' (password: DEV_TEST_USER_PASSWORD")
    print("or the default in scripts/seed_test_org.py).")
    print(f"Sign in at {settings.public_app_url.rstrip('/')}/t/{tenant_slug}/sign-in")
    for person in people:
        reports = f"RM {names[person.manager]}" if person.manager else "top of the chart"
        viewer = "  (Viewer)" if person.role == VIEWER else ""
        print(f"  {person.employee_id}  {person.email:<40} {person.title:<34} {reports}{viewer}")
    print("Approval groups: " + ", ".join(groups))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tenant", help="Workspace shortname (default: DEV_TENANT_SLUG)")
    arguments = parser.parse_args()
    asyncio.run(seed(arguments.tenant or get_settings().development_tenant_slug))
