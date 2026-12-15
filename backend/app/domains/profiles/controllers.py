import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.configuration.models import ConfigurationItem, DepartmentSite
from app.domains.configuration.org import load_org_catalog
from app.domains.directory.models import DirectoryEmployee
from app.domains.directory.org_sync import has_own_name, hr_record_for, refresh_member_from_hr
from app.domains.ideas.models import Idea, IdeaStatus
from app.domains.identity.models import Membership, User
from app.domains.profiles.schemas import (
    ContributionDay,
    OrgOption,
    ProfilePhotoResult,
    ProfileSettings,
    ProfileSummary,
    ProfileUpdateCommand,
    TourId,
    TourProgress,
)

MAX_PROFILE_PHOTO_BYTES = 2 * 1024 * 1024
TOURS_KEY = "tours"


class InvalidProfileError(ValueError):
    """A profile change that can't be saved; the message is safe to show."""


class InvalidProfilePhotoError(Exception):
    pass


async def _hr_record(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, membership: Membership | None
) -> DirectoryEmployee | None:
    """The current HR record that owns this member's profile fields, if any."""
    if membership is None:
        return None
    record = await hr_record_for(session, tenant_id, user_id)
    if record is None or membership.employee_number not in (None, record.employee_id):
        return None
    return record


def _detected_image_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(data) >= 12 and data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return None


async def read_profile(
    tenant_id: uuid.UUID,
    tenant_name: str,
    user_id: uuid.UUID,
    roles: list[str],
    session: AsyncSession,
) -> ProfileSummary:
    first_day = datetime.now(UTC).date() - timedelta(days=364)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        await refresh_member_from_hr(session, tenant_id, user_id)
        user = await session.get(User, user_id)
        submitted_dates = list(
            (
                await session.scalars(
                    select(Idea.submitted_at).where(
                        Idea.tenant_id == tenant_id,
                        Idea.submitter_user_id == user_id,
                        Idea.submitted_at.is_not(None),
                        Idea.submitted_at >= datetime.combine(first_day, datetime.min.time(), UTC),
                    )
                )
            ).all()
        )
        statuses = list(
            (
                await session.scalars(
                    select(Idea.status).where(
                        Idea.tenant_id == tenant_id,
                        Idea.submitter_user_id == user_id,
                    )
                )
            ).all()
        )
        counts = Counter(value.date() for value in submitted_dates if value)
        settings = ProfileSettings.model_validate(user.profile_settings or {})
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        )
        sites, departments = await _org_options(session, tenant_id)
        hr = await _hr_record(session, tenant_id, user_id, membership)
        return ProfileSummary(
            display_name=user.display_name,
            email=user.email,
            tenant_name=tenant_name,
            roles=roles,
            settings=settings,
            contributions=[
                ContributionDay(date=day, count=counts[day])
                for offset in range(365)
                if (day := first_day + timedelta(days=offset))
            ],
            total_ideas=len(statuses),
            submitted_ideas=sum(status != IdeaStatus.DRAFT for status in statuses),
            has_photo=user.avatar_data is not None,
            avatar_updated_at=user.avatar_updated_at,
            site_id=membership.site_id if membership else None,
            department_id=membership.department_id if membership else None,
            org_source=membership.org_source if membership else "",
            sites=sites,
            departments=departments,
            hr_managed=hr is not None,
            name_from_hr=hr is not None and has_own_name(hr),
        )


async def _org_options(
    session: AsyncSession, tenant_id: uuid.UUID
) -> tuple[list[OrgOption], list[OrgOption]]:
    items = (
        await session.scalars(
            select(ConfigurationItem)
            .where(
                ConfigurationItem.tenant_id == tenant_id,
                ConfigurationItem.is_active.is_(True),
                ConfigurationItem.kind.in_(("site", "department")),
            )
            .order_by(ConfigurationItem.sort_order, ConfigurationItem.name)
        )
    ).all()
    scopes: dict[uuid.UUID, list[uuid.UUID]] = {}
    for department_id, site_id in (
        await session.execute(
            select(DepartmentSite.department_id, DepartmentSite.site_id).where(
                DepartmentSite.tenant_id == tenant_id
            )
        )
    ).all():
        scopes.setdefault(department_id, []).append(site_id)
    options = [
        (
            item.kind,
            OrgOption(
                id=item.id,
                name=item.name,
                site_ids=scopes.get(item.id, []),
                applies_to_all_sites=item.applies_to_all_sites,
            ),
        )
        for item in items
    ]
    return (
        [option for kind, option in options if kind == "site"],
        [option for kind, option in options if kind == "department"],
    )


async def update_profile(
    tenant_id: uuid.UUID,
    tenant_name: str,
    user_id: uuid.UUID,
    roles: list[str],
    command: ProfileUpdateCommand,
    session: AsyncSession,
) -> ProfileSummary:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        )
        hr = await _hr_record(session, tenant_id, user_id, membership)
        name = command.display_name.strip()
        if hr is not None and has_own_name(hr) and name != user.display_name:
            raise InvalidProfileError(
                "Your name comes from the HR directory. Ask HR to correct it there."
            )
        user.display_name = name
        # Tour progress lives beside the editable settings; a profile save must not reset it.
        tours = (user.profile_settings or {}).get(TOURS_KEY)
        user.profile_settings = {
            **command.settings.model_dump(),
            **({TOURS_KEY: tours} if tours else {}),
        }
        if hr is not None and membership is not None:
            if {"site_id", "department_id"} & command.model_fields_set and (
                command.site_id != membership.site_id
                or command.department_id != membership.department_id
            ):
                raise InvalidProfileError(
                    "Your site and department come from the HR directory. "
                    "Ask HR or a Workspace Admin to change them."
                )
        elif {"site_id", "department_id"} & command.model_fields_set:
            catalog = await load_org_catalog(session, tenant_id)
            if command.site_id and command.site_id not in catalog.site_ids:
                raise InvalidProfileError("Choose a site from the list.")
            if command.department_id and command.department_id not in catalog.department_ids:
                raise InvalidProfileError("Choose a department from the list.")
            if membership and (
                membership.site_id != command.site_id
                or membership.department_id != command.department_id
            ):
                # Only people with no HR record choose their own site and department.
                membership.site_id = command.site_id
                membership.department_id = command.department_id
                membership.org_source = "self"
    return await read_profile(tenant_id, tenant_name, user_id, roles, session)


async def save_profile_photo(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    content_type: str,
    data: bytes,
    session: AsyncSession,
) -> ProfilePhotoResult:
    detected_type = _detected_image_type(data)
    if not data or len(data) > MAX_PROFILE_PHOTO_BYTES:
        raise InvalidProfilePhotoError("Choose an image smaller than 2 MB.")
    if detected_type is None or detected_type != content_type.casefold():
        raise InvalidProfilePhotoError("Choose a valid JPEG, PNG, or WebP image.")
    now = datetime.now(UTC)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        user.avatar_data = data
        user.avatar_content_type = detected_type
        user.avatar_updated_at = now
    return ProfilePhotoResult(avatar_updated_at=now)


async def remove_profile_photo(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> None:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        user.avatar_data = None
        user.avatar_content_type = None
        user.avatar_updated_at = None


async def read_profile_photo(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> tuple[bytes, str, datetime]:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        if user.avatar_data is None or user.avatar_content_type is None:
            raise InvalidProfilePhotoError("Profile photo not found.")
        return user.avatar_data, user.avatar_content_type, user.avatar_updated_at or user.updated_at


async def read_member_photo(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> tuple[bytes, str, datetime]:
    """A colleague's photo, only for people who belong to this workspace."""
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        member = await session.scalar(
            select(Membership.id).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        )
        user = await session.get(User, user_id) if member else None
        if user is None or user.avatar_data is None or user.avatar_content_type is None:
            raise InvalidProfilePhotoError("Profile photo not found.")
        return user.avatar_data, user.avatar_content_type, user.avatar_updated_at or user.updated_at


def _tour_progress(settings: dict[str, object] | None) -> TourProgress:
    raw = (settings or {}).get(TOURS_KEY)
    if not isinstance(raw, dict):
        return TourProgress()
    return TourProgress(seen={key: value for key, value in raw.items() if isinstance(value, int)})


async def read_tour_progress(
    tenant_id: uuid.UUID, user_id: uuid.UUID, session: AsyncSession
) -> TourProgress:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        return _tour_progress(user.profile_settings)


async def mark_tour_seen(
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    tour_id: TourId,
    version: int,
    session: AsyncSession,
) -> TourProgress:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        progress = _tour_progress(user.profile_settings)
        progress.seen[tour_id] = max(version, progress.seen.get(tour_id, 0))
        # Reassign rather than mutate so SQLAlchemy persists the JSONB change.
        user.profile_settings = {**(user.profile_settings or {}), TOURS_KEY: progress.seen}
        return progress
