"""A person's site and department, as configured items.

HR files carry a location and a department as free text. They are matched to the configured
Sites and Departments by name, code or the HR text an item was made from (ignoring case and
extra spaces), so the same lists drive the HR feed, people's profiles and the idea form.
``directory.org_sync`` creates the items HR names that don't exist yet.

A site can take several HR locations (``ConfigurationItem.hr_names``): exact texts, and
patterns with ``*`` and ``?`` such as ``neou_*``. An exact match always wins; among patterns
the most specific (most literal characters) wins. A site grouped into another
(``guidance.merged_into``) matches nothing: its HR locations moved to that site.
"""

import fnmatch
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.configuration.models import ConfigurationItem, DepartmentSite


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


def is_pattern(name: str) -> bool:
    return "*" in name or "?" in name


def clean_hr_name(value: str) -> str:
    return " ".join(value.split())


def merged_into(item: ConfigurationItem) -> str | None:
    """The site this one was grouped into, if any."""
    value = (item.guidance or {}).get("merged_into")
    return str(value) if value else None


def site_names(item: ConfigurationItem) -> tuple[set[str], set[str]]:
    """The exact keys and the patterns that place HR people at this site."""
    exact = {_key(item.name), item.code.strip().casefold()}
    if item.guidance.get("hr_name"):
        exact.add(_key(str(item.guidance["hr_name"])))
    patterns: set[str] = set()
    for name in item.hr_names or []:
        (patterns if is_pattern(name) else exact).add(_key(name))
    return exact - {""}, patterns - {""}


@dataclass
class SiteMatcher:
    """HR location text -> site id. Higher ``rank`` wins between equal exact names."""

    exact: dict[str, tuple[tuple[int, ...], uuid.UUID]] = field(default_factory=dict)
    patterns: list[tuple[str, int, tuple[int, ...], uuid.UUID]] = field(default_factory=list)

    def add(self, item: ConfigurationItem, rank: tuple[int, ...] = ()) -> None:
        exact, patterns = site_names(item)
        for key in exact:
            current = self.exact.get(key)
            if current is None or rank > current[0]:
                self.exact[key] = (rank, item.id)
        for pattern in patterns:
            literal = sum(1 for character in pattern if character not in "*?")
            self.patterns.append((pattern, literal, rank, item.id))

    def match(self, location: str) -> uuid.UUID | None:
        key = _key(location)
        if not key:
            return None
        if key in self.exact:
            return self.exact[key][1]
        best: tuple[int, tuple[int, ...], uuid.UUID] | None = None
        for pattern, literal, rank, site_id in self.patterns:
            if fnmatch.fnmatchcase(key, pattern) and (
                best is None or (literal, rank) > (best[0], best[1])
            ):
                best = (literal, rank, site_id)
        return best[2] if best else None


def site_matcher(items: Iterable[ConfigurationItem], active_only: bool) -> SiteMatcher:
    """A matcher over sites; active sites win over inactive ones, grouped sites never match."""
    matcher = SiteMatcher()
    for item in items:
        if item.kind != "site" or merged_into(item) or (active_only and not item.is_active):
            continue
        matcher.add(item, (int(item.is_active),))
    return matcher


@dataclass
class OrgCatalog:
    sites: SiteMatcher = field(default_factory=SiteMatcher)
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
    catalog = OrgCatalog(sites=site_matcher(items, active_only=True))
    for item in items:
        if item.kind == "site":
            catalog.site_ids.add(item.id)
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
    site_id = catalog.sites.match(location) if location.strip() else None
    candidates = catalog.departments.get(_key(department), []) if department else []
    # Prefer a department scoped to the person's site, then one for all sites.
    department_id = next(
        (item for item, _, sites in candidates if site_id and site_id in sites), None
    ) or next((item for item, all_sites, _ in candidates if all_sites or not site_id), None)
    if department_id is None and len(candidates) == 1:
        department_id = candidates[0][0]
    return site_id, department_id
