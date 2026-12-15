"""Idea references: IDEA-FY<AABB>-<SITE>-<serial>, e.g. IDEA-FY2627-AHD-0001.

* AABB is the financial year (April to March): 1 Apr 2026 – 31 Mar 2027 is FY2627.
* SITE is the site's short code, set in Admin › Sites (``ConfigurationItem.short_code``).
* The serial restarts at 0001 for each site in each financial year and is never reused.

Ideas made before this format keep their IDEA-2026-XXXXXXXX references.
"""

import re
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.configuration.models import ConfigurationItem
from app.domains.ideas.models import IdeaReferenceCounter
from app.domains.identity.models import Membership

INDIA = ZoneInfo("Asia/Kolkata")
# For an idea with no site, e.g. a person HR has not placed at one yet.
NO_SITE_CODE = "GRP"
SHORT_CODE_PATTERN = r"^[A-Z0-9]{2,6}$"
_REFERENCE = re.compile(r"^IDEA-FY\d{4}-(?P<site>[A-Z0-9]{2,6})-\d+$")


def financial_year(day: date) -> str:
    """'2627' for any day from 1 April 2026 to 31 March 2027."""
    start = day.year if day.month >= 4 else day.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def default_short_code(name: str, taken: set[str]) -> str:
    """A starting short code from a site's name: initials for several words, else 3 letters.

    Corporate Office -> CO, Ahmedabad -> AHM. Adds a number when the code is taken.
    """
    words = re.findall(r"[A-Za-z0-9]+", name.upper())
    if len(words) >= 2:
        base = "".join(word[0] for word in words)[:4]
    else:
        base = (words[0] if words else "")[:3]
    if len(base) < 2:
        base = (base + "SITE")[:3]
    code, n = base, 2
    while code in taken:
        suffix = str(n)
        code, n = base[: 6 - len(suffix)] + suffix, n + 1
    taken.add(code)
    return code


async def site_short_code(
    session: AsyncSession, tenant_id: uuid.UUID, site_id: uuid.UUID | None
) -> str:
    """The site's short code, giving it a default one first if it has none."""
    if site_id is None:
        return NO_SITE_CODE
    site = await session.scalar(
        select(ConfigurationItem).where(
            ConfigurationItem.tenant_id == tenant_id,
            ConfigurationItem.id == site_id,
            ConfigurationItem.kind == "site",
        )
    )
    if site is None:
        return NO_SITE_CODE
    if not site.short_code:
        taken = set(
            (
                await session.scalars(
                    select(ConfigurationItem.short_code).where(
                        ConfigurationItem.tenant_id == tenant_id,
                        ConfigurationItem.kind == "site",
                        ConfigurationItem.short_code.is_not(None),
                    )
                )
            ).all()
        )
        site.short_code = default_short_code(site.name, taken)
        await session.flush()
    return site.short_code


async def submitter_site_id(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> uuid.UUID | None:
    return await session.scalar(
        select(Membership.site_id).where(
            Membership.tenant_id == tenant_id, Membership.user_id == user_id
        )
    )


async def next_reference(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    site_id: uuid.UUID | None,
    today: date | None = None,
) -> str:
    """Hand out the next reference for the site; safe when two ideas are saved at once."""
    fy = financial_year(today or datetime.now(INDIA).date())
    code = await site_short_code(session, tenant_id, site_id)
    statement = (
        insert(IdeaReferenceCounter)
        .values(
            id=uuid.uuid4(), tenant_id=tenant_id, financial_year=fy, site_code=code, last_serial=1
        )
        .on_conflict_do_update(
            constraint="uq_idea_reference_counters_scope",
            set_={"last_serial": IdeaReferenceCounter.last_serial + 1},
        )
        .returning(IdeaReferenceCounter.last_serial)
    )
    serial = (await session.execute(statement)).scalar_one()
    return f"IDEA-FY{fy}-{code}-{serial:04d}"


def reference_site_code(reference: str) -> str | None:
    """The site code in a new-format reference; None for older references."""
    match = _REFERENCE.match(reference)
    return match.group("site") if match else None


__all__ = [
    "NO_SITE_CODE",
    "SHORT_CODE_PATTERN",
    "default_short_code",
    "financial_year",
    "next_reference",
    "reference_site_code",
    "site_short_code",
    "submitter_site_id",
]
