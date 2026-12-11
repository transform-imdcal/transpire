"""Add a small cast of fake people to a development workspace, for testing approvals.

Development only and idempotent: run it again to reset everyone's password, roles and HR
record. Every person signs in with the same password: ``DEV_TEST_USER_PASSWORD`` from the
environment, or the default below. Emails use the reserved ``transpire.example.com`` domain,
so nothing is ever delivered to a real person.

The people come with HR directory rows (reporting manager and head of department), so
dynamic "Reporting manager" and "Head of department" steps route to them, and with three
approval groups for fixed steps.

    .venv/bin/python scripts/seed_test_users.py                  # the DEV_TENANT_SLUG workspace
    .venv/bin/python scripts/seed_test_users.py --tenant other   # another workspace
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
from app.domains.identity.access import CONTRIBUTOR, VIEWER, WORKSPACE_ADMIN, WORKSPACE_ROLES
from app.domains.identity.models import Membership, MembershipStatus, Role, User, membership_roles
from app.domains.identity.services import hash_password
from app.domains.tenants.models import Tenant

DEFAULT_PASSWORD = "Transpire-Test#2026"
DOMAIN = "transpire.example.com"
LOCATION = "Bavla"


@dataclass(frozen=True)
class Person:
    employee_id: str
    first: str
    last: str
    department: str
    role: str
    manager: str | None  # employee ID of the reporting manager
    hod: str | None  # employee ID of the head of department
    note: str

    @property
    def name(self) -> str:
        return f"{self.first} {self.last}"

    @property
    def email(self) -> str:
        return f"{self.first}.{self.last}@{DOMAIN}".lower()


PEOPLE = (
    Person("T9001", "Priya", "Sharma", "Operations", CONTRIBUTOR, None, None, "HoD, Operations"),
    Person("T9002", "Rahul", "Mehta", "Operations", CONTRIBUTOR, "T9001", "T9001", "Manager"),
    Person("T9003", "Anita", "Desai", "Operations", CONTRIBUTOR, "T9002", "T9001", "Submitter"),
    Person("T9004", "Vikram", "Rao", "Operations", CONTRIBUTOR, "T9002", "T9001", "Submitter"),
    Person("T9005", "Neha", "Kapoor", "Finance", CONTRIBUTOR, "T9007", "T9007", "Finance Head"),
    Person("T9006", "Arjun", "Nair", "Excellence", CONTRIBUTOR, "T9007", "T9007", "OE Head"),
    Person("T9007", "Sunil", "Verma", "Plant", CONTRIBUTOR, None, None, "Plant Head"),
    Person("T9008", "Kavita", "Joshi", "HR & Support", WORKSPACE_ADMIN, None, None, "Admin"),
    Person("T9009", "Deepak", "Iyer", "Operations", VIEWER, "T9002", "T9001", "Viewer"),
)
GROUPS = {
    "Finance Head": ["T9005"],
    "OE Head": ["T9006"],
    "Plant Leadership": ["T9007"],
}


async def seed(tenant_slug: str) -> None:
    settings = get_settings()
    if settings.environment.casefold() == "production":
        raise RuntimeError("Test users are never seeded in production.")
    password = os.environ.get("DEV_TEST_USER_PASSWORD") or DEFAULT_PASSWORD
    if len(password) < 12:
        raise RuntimeError("DEV_TEST_USER_PASSWORD must contain at least 12 characters.")
    password_hash = hash_password(password)
    now = datetime.now(UTC)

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
        names = {person.employee_id: person.name for person in PEOPLE}
        for person in PEOPLE:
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
            employee.location = LOCATION
            employee.department = person.department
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
            employee.row_hash = hashlib.sha256(
                f"{person}".encode()
            ).hexdigest()  # Any later HR file replaces these rows.

        for name, employee_ids in GROUPS.items():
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

    print(f"Test users are ready in '{tenant_slug}' (password: DEV_TEST_USER_PASSWORD or the")
    print("default in scripts/seed_test_users.py).")
    print(f"Sign in at {settings.public_app_url.rstrip('/')}/t/{tenant_slug}/sign-in")
    for person in PEOPLE:
        reports = f"RM {names[person.manager]}" if person.manager else "no RM"
        print(f"  {person.email:<38} {person.note:<16} {reports}")
    print("Approval groups: " + ", ".join(GROUPS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tenant", help="Workspace shortname (default: DEV_TENANT_SLUG)")
    arguments = parser.parse_args()
    asyncio.run(seed(arguments.tenant or get_settings().development_tenant_slug))
