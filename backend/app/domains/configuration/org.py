"""A person's site and department, as configured items.

HR files carry a location and a department as free text. They are matched to the configured
Sites and Departments by name, code or the HR text an item was made from (ignoring case and
extra spaces), so the same lists drive the HR feed, people's profiles and the idea form.
``directory.org_sync`` creates the items HR names that don't exist yet.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.configuration.models import ConfigurationItem, DepartmentSite


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


@dataclass
class OrgCatalog:
    sites: dict[str, uuid.UUID] = field(default_factory=dict)
    # casefolded name -> [(department id, applies to all sites, its site ids)]
    departments: dict[str, list[tuple[uuid.UUID, bool, set[uuid.UUID]]]] = field(
        default_factory=dict
    )
    site_ids: set[uuid.UUID] = field(default_factory=set)
    department_ids: set[uuid.UUID] = field(default_factory=set)


async def load_org_catalog(session: AsyncSession, tenant_id: uuid.UUID) -> OrgCatalog:
    items = (
        await session.scalars(
            select(ConfigurationItem).where(
                ConfigurationItem.tenant_id == tenant_id,
                ConfigurationItem.is_active.is_(True),
                ConfigurationItem.kind.in_(("site", "department")),
            )
        )
    ).all()
    scopes: dict[uuid.UUID, set[uuid.UUID]] = {}
    for department_id, site_id in (
        await session.execute(
            select(DepartmentSite.department_id, DepartmentSite.site_id).where(
                DepartmentSite.tenant_id == tenant_id
            )
        )
    ).all():
        scopes.setdefault(department_id, set()).add(site_id)
    catalog = OrgCatalog()
    for item in items:
        if item.kind == "site":
            catalog.site_ids.add(item.id)
            catalog.sites.setdefault(_key(item.name), item.id)
            catalog.sites.setdefault(item.code.strip().casefold(), item.id)
            if item.guidance.get("hr_name"):
                catalog.sites.setdefault(_key(str(item.guidance["hr_name"])), item.id)
        else:
            catalog.department_ids.add(item.id)
            entry = (item.id, item.applies_to_all_sites, scopes.get(item.id, set()))
            for name in {_key(item.name), _key(str(item.guidance.get("hr_name") or ""))} - {""}:
                catalog.departments.setdefault(name, []).append(entry)
    return catalog


def match_org(
    catalog: OrgCatalog, location: str, department: str
) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """The configured site and department for HR text, or None where nothing matches."""
    site_id = catalog.sites.get(_key(location)) if location.strip() else None
    candidates = catalog.departments.get(_key(department), []) if department else []
    # Prefer a department scoped to the person's site, then one for all sites.
    department_id = next(
        (item for item, _, sites in candidates if site_id and site_id in sites), None
    ) or next((item for item, all_sites, _ in candidates if all_sites or not site_id), None)
    if department_id is None and len(candidates) == 1:
        department_id = candidates[0][0]
    return site_id, department_id
