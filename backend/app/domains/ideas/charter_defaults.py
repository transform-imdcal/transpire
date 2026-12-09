"""Charter defaults an administrator sets: who facilitates Kaizens by default.

Each site can have its own OE Lead / Facilitator, with one workspace-wide fallback. A Kaizen's
charter starts with that person; the team can still change it. Stored in the tenant settings.
"""

import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.models import ConfigurationItem
from app.domains.identity.models import Membership, MembershipStatus, User
from app.domains.tenants.models import Tenant

SETTINGS_KEY = "charter_defaults"


class CharterDefaultsPerson(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str


class SiteFacilitator(BaseModel):
    site_id: uuid.UUID
    site_name: str = ""
    oe_lead_user_id: uuid.UUID | None = None


class CharterDefaultsCommand(BaseModel):
    oe_lead_user_id: uuid.UUID | None = None
    sites: list[SiteFacilitator] = Field(default_factory=list, max_length=500)


class CharterDefaults(CharterDefaultsCommand):
    people: list[CharterDefaultsPerson] = Field(default_factory=list)


class CharterDefaultsError(ValueError):
    """A defaults change that can't be saved; the message is safe to show."""


def _stored(tenant: Tenant | None) -> dict[str, object]:
    value = (tenant.settings or {}).get(SETTINGS_KEY) if tenant else None
    return value if isinstance(value, dict) else {}


async def _people(session: AsyncSession, tenant_id: uuid.UUID) -> list[CharterDefaultsPerson]:
    rows = (
        await session.execute(
            select(User.id, User.display_name, User.email)
            .join(Membership, Membership.user_id == User.id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.status == MembershipStatus.ACTIVE,
            )
            .order_by(User.display_name)
        )
    ).all()
    return [
        CharterDefaultsPerson(user_id=row[0], display_name=row[1], email=row[2]) for row in rows
    ]


async def get_charter_defaults(tenant_id: uuid.UUID, session: AsyncSession) -> CharterDefaults:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        stored = _stored(await session.get(Tenant, tenant_id))
        by_site = (
            stored.get("oe_lead_by_site") if isinstance(stored.get("oe_lead_by_site"), dict) else {}
        )
        sites = (
            await session.execute(
                select(ConfigurationItem.id, ConfigurationItem.name)
                .where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.kind == "site",
                    ConfigurationItem.is_active.is_(True),
                )
                .order_by(ConfigurationItem.sort_order, ConfigurationItem.name)
            )
        ).all()
        default = stored.get("oe_lead_user_id")
        return CharterDefaults(
            oe_lead_user_id=uuid.UUID(str(default)) if default else None,
            sites=[
                SiteFacilitator(
                    site_id=site_id,
                    site_name=name,
                    oe_lead_user_id=uuid.UUID(str(by_site[str(site_id)]))
                    if by_site.get(str(site_id))
                    else None,
                )
                for site_id, name in sites
            ],
            people=await _people(session, tenant_id),
        )


async def update_charter_defaults(
    tenant_id: uuid.UUID, command: CharterDefaultsCommand, session: AsyncSession
) -> CharterDefaults:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        allowed = {person.user_id for person in await _people(session, tenant_id)}
        chosen = [command.oe_lead_user_id, *(site.oe_lead_user_id for site in command.sites)]
        if any(person and person not in allowed for person in chosen):
            raise CharterDefaultsError("Choose people who are active in this workspace.")
        tenant = await session.get(Tenant, tenant_id)
        tenant.settings = {
            **(tenant.settings or {}),
            SETTINGS_KEY: {
                "oe_lead_user_id": str(command.oe_lead_user_id)
                if command.oe_lead_user_id
                else None,
                "oe_lead_by_site": {
                    str(site.site_id): str(site.oe_lead_user_id)
                    for site in command.sites
                    if site.oe_lead_user_id
                },
            },
        }
    return await get_charter_defaults(tenant_id, session)


async def default_oe_lead(
    session: AsyncSession, tenant_id: uuid.UUID, site_id: uuid.UUID | None
) -> User | None:
    """The site's OE Lead / Facilitator, else the workspace default, if they're still active."""
    stored = _stored(await session.get(Tenant, tenant_id))
    by_site = (
        stored.get("oe_lead_by_site") if isinstance(stored.get("oe_lead_by_site"), dict) else {}
    )
    chosen = (by_site.get(str(site_id)) if site_id else None) or stored.get("oe_lead_user_id")
    if not chosen:
        return None
    return await session.scalar(
        select(User)
        .join(Membership, Membership.user_id == User.id)
        .where(
            User.id == uuid.UUID(str(chosen)),
            Membership.tenant_id == tenant_id,
            Membership.status == MembershipStatus.ACTIVE,
        )
    )
