"""Group sites: one physical site that HR reports as several locations (cost centres).

A site's ``hr_names`` lists the HR location texts that place people at it, exactly or by
pattern (``neou_*``), so future cost centres land on it without a new site appearing.

Grouping folds sites that already exist (made from those HR locations before anyone grouped
them) into one target site, in a single transaction:

* people's profile site, ideas and charters (and so projects) move to the target. A grouping
  corrects one place recorded several ways, so unlike a person moving site, ideas move too;
* department-to-site links move, without duplicates;
* approval-workflow conditions naming a grouped site name the target instead, in every
  version, so routing keeps matching;
* the grouped sites' HR locations move to the target, and the grouped sites are deactivated
  and marked ``guidance.merged_into``: they leave every picker and match nothing, but old
  audit entries and idea references (``IDEA-FY…-N13-0004``) still make sense.

There is no automatic undo: take an HR location off the target and the next HR sync places
its people at a site of its own again; ideas already moved stay where they are.
"""

import copy
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.models import ConfigurationItem, DepartmentSite, WorkflowVersion
from app.domains.configuration.org import is_pattern, merged_into, site_names
from app.domains.configuration.schemas import SiteGroupResult, SiteGroupSource
from app.domains.ideas.models import Idea, ProjectCharter
from app.domains.identity.models import Membership
from app.domains.identity.schemas import SessionIdentity


class SiteGroupError(Exception):
    """A grouping or HR-location problem worth showing as-is."""


class SiteNotFoundError(Exception):
    pass


def _key(value: str) -> str:
    return " ".join(value.split()).casefold()


async def _active_sites(session: AsyncSession, tenant_id: uuid.UUID) -> list[ConfigurationItem]:
    return list(
        (
            await session.scalars(
                select(ConfigurationItem).where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.kind == "site",
                    ConfigurationItem.is_active.is_(True),
                )
            )
        ).all()
    )


async def check_hr_names(
    session: AsyncSession, tenant_id: uuid.UUID, site_id: uuid.UUID | None, names: list[str]
) -> None:
    """Refuse an HR location another active site already claims.

    An exact text may belong to one site only; a pattern may not repeat another site's
    pattern. Overlapping patterns are allowed: the most specific one wins.
    """
    others = [item for item in await _active_sites(session, tenant_id) if item.id != site_id]
    for name in names:
        key = _key(name)
        for other in others:
            exact, patterns = site_names(other)
            if is_pattern(name) and key in patterns:
                raise SiteGroupError(f"{other.name} already uses the pattern {name}.")
            if not is_pattern(name) and key in exact:
                if key in {_key(other.name), other.code.casefold()}:
                    raise SiteGroupError(
                        f"{name} is already the site {other.name}. Group that site into this "
                        "one instead, so its people and ideas move too."
                    )
                raise SiteGroupError(f"{name} already belongs to {other.name}.")


def _replace_sites(nodes: list[Any], mapping: Mapping[str, str]) -> bool:
    """Point site conditions at the target site. Changes ``nodes`` in place."""
    changed = False
    for node in nodes:
        if not isinstance(node, dict) or node.get("type") != "condition":
            continue
        for rule in node.get("rules") or []:
            if not isinstance(rule, dict) or rule.get("field") != "site_id":
                continue
            values: list[str] = []
            for value in rule.get("values") or []:
                replaced = mapping.get(str(value).casefold(), str(value))
                if replaced.casefold() not in {item.casefold() for item in values}:
                    values.append(replaced)
            if values != list(rule.get("values") or []):
                rule["values"] = values
                changed = True
        changed = _replace_sites(node.get("yes") or [], mapping) or changed
        changed = _replace_sites(node.get("no") or [], mapping) or changed
    return changed


async def _count(
    session: AsyncSession, column: Any, tenant_column: Any, tenant_id: uuid.UUID, site_id: uuid.UUID
) -> int:
    return int(
        await session.scalar(
            select(func.count()).where(tenant_column == tenant_id, column == site_id)
        )
        or 0
    )


async def group_sites(
    *,
    tenant_id: uuid.UUID,
    target_id: uuid.UUID,
    site_ids: list[uuid.UUID],
    actor: SessionIdentity,
    apply: bool,
    session: AsyncSession,
) -> SiteGroupResult:
    """Preview (``apply=False``) or carry out folding ``site_ids`` into ``target_id``."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        ids = list(dict.fromkeys(site_ids))
        rows = (
            await session.scalars(
                select(ConfigurationItem)
                .where(
                    ConfigurationItem.tenant_id == tenant_id,
                    ConfigurationItem.id.in_([target_id, *ids]),
                )
                .with_for_update()
            )
        ).all()
        by_id = {item.id: item for item in rows}
        target = by_id.get(target_id)
        if target is None or target.kind != "site":
            raise SiteNotFoundError
        if not target.is_active or merged_into(target):
            raise SiteGroupError("Group sites into an active site.")
        if target_id in ids:
            raise SiteGroupError("A site cannot be grouped into itself.")
        sources: list[ConfigurationItem] = []
        for site_id in ids:
            item = by_id.get(site_id)
            if item is None or item.kind != "site":
                raise SiteNotFoundError
            if merged_into(item):
                raise SiteGroupError(f"{item.name} is already grouped into another site.")
            sources.append(item)

        summaries = [
            SiteGroupSource(
                id=item.id,
                name=item.name,
                code=item.code,
                people=await _count(
                    session, Membership.site_id, Membership.tenant_id, tenant_id, item.id
                ),
                ideas=await _count(session, Idea.site_id, Idea.tenant_id, tenant_id, item.id),
                charters=await _count(
                    session, ProjectCharter.site_id, ProjectCharter.tenant_id, tenant_id, item.id
                ),
            )
            for item in sources
        ]
        source_ids = [item.id for item in sources]
        links = (
            await session.scalars(
                select(DepartmentSite).where(
                    DepartmentSite.tenant_id == tenant_id, DepartmentSite.site_id.in_(source_ids)
                )
            )
        ).all()
        mapping = {str(item.id).casefold(): str(target.id) for item in sources}
        versions = (
            await session.scalars(
                select(WorkflowVersion).where(WorkflowVersion.tenant_id == tenant_id)
            )
        ).all()
        rewritten: list[tuple[WorkflowVersion, list[Any]]] = []
        for version in versions:
            flow = copy.deepcopy(list(version.flow or []))
            if _replace_sites(flow, mapping):
                rewritten.append((version, flow))

        # HR texts that placed people at the grouped sites now place them at the target.
        known = {_key(name) for name in target.hr_names or []}
        added: list[str] = []
        for item in sources:
            hr_text = str(item.guidance.get("hr_name") or "")
            for name in [*(item.hr_names or []), hr_text, item.name]:
                name = " ".join(name.split())
                if name and _key(name) not in known and _key(name) != _key(target.name):
                    known.add(_key(name))
                    added.append(name)

        result = SiteGroupResult(
            target_id=target.id,
            target_name=target.name,
            applied=apply,
            sources=summaries,
            people=sum(item.people for item in summaries),
            ideas=sum(item.ideas for item in summaries),
            charters=sum(item.charters for item in summaries),
            department_links=len(links),
            workflow_versions=len(rewritten),
            hr_names_added=added,
        )
        if not apply:
            return result

        for model in (Membership, Idea, ProjectCharter):
            await session.execute(
                update(model)
                .where(model.tenant_id == tenant_id, model.site_id.in_(source_ids))
                .values(site_id=target.id)
                .execution_options(synchronize_session=False)
            )
        existing = set(
            (
                await session.scalars(
                    select(DepartmentSite.department_id).where(
                        DepartmentSite.tenant_id == tenant_id, DepartmentSite.site_id == target.id
                    )
                )
            ).all()
        )
        for link in links:
            if link.department_id in existing:
                await session.execute(delete(DepartmentSite).where(DepartmentSite.id == link.id))
            else:
                link.site_id = target.id
                existing.add(link.department_id)
        for version, flow in rewritten:
            version.flow = flow
        target.hr_names = [*(target.hr_names or []), *added]
        now = datetime.now(UTC).isoformat()
        for item in sources:
            item.is_active = False
            item.hr_names = []
            item.guidance = {
                **(item.guidance or {}),
                "merged_into": str(target.id),
                "merged_into_name": target.name,
                "merged_at": now,
            }
        await session.flush()
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=actor.user.id,
            subject_user_id=actor.user.id,
            event_type="configuration.sites_grouped",
            entity_type="configuration_item",
            entity_id=target.id,
            entity_reference=target.name[:100],
            summary=(
                f"Grouped {len(sources)} site(s) into {target.name}: "
                f"{', '.join(item.name for item in sources)[:300]}."
            ),
            details=result.model_dump(mode="json"),
        )
        return result
