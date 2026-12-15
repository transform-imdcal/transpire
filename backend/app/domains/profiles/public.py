"""A colleague's public profile: who they are and what they contributed, nothing private.

Shown to anyone in the workspace. It never lists the person's ideas or projects (those keep
their own access rules) and never shows their reporting line or admin details. Only what
both people share appears in "You and …": ideas the viewer can already open.

Savings appear only when the person turned ``show_savings_on_profile`` on, and only to
viewers the Idea Bank's financial policy lets see money.
"""

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.tenant_context import apply_tenant_to_transaction
from app.domains.audit.controllers import record_audit_event
from app.domains.configuration.models import ConfigurationItem
from app.domains.directory.models import DirectoryEmployee, DirectorySource
from app.domains.ideas.controllers import (
    JOINABLE_STATUSES,
    join_state_for,
)
from app.domains.ideas.endorsements import _blocked_reason
from app.domains.ideas.leaderboard import _period, standing_of
from app.domains.ideas.models import (
    Idea,
    IdeaEndorsement,
    IdeaJoinRequest,
    IdeaStatus,
    ProjectCharter,
)
from app.domains.identity.access import ROLES_BY_KEY, can_contribute
from app.domains.identity.models import (
    AuthSession,
    Membership,
    MembershipStatus,
    Role,
    User,
    membership_roles,
)
from app.domains.profiles.schemas import (
    ContributionDay,
    MyWork,
    OwnOverview,
    ProfileActionIdea,
    ProfileSettings,
    PublicContribution,
    PublicProfile,
    PublicStanding,
    SharedIdea,
)
from app.domains.projects.controllers import assign_project_team
from app.domains.projects.models import Project, ProjectTeamMember
from app.domains.tenants.models import Tenant

ACTIVE_TEAM_STATUSES = ("invited", "accepted")
MAX_ACTION_IDEAS = 50
# Ideas that can still gain an endorser or a team member are offered first.
_CLOSED = (IdeaStatus.REJECTED, IdeaStatus.WITHDRAWN)


class PersonNotFoundError(Exception):
    pass


class TeamInviteError(Exception):
    pass


async def role_keys(session: AsyncSession, membership_id: uuid.UUID) -> list[str]:
    return list(
        (
            await session.scalars(
                select(Role.key)
                .join(membership_roles, membership_roles.c.role_id == Role.id)
                .where(membership_roles.c.membership_id == membership_id)
            )
        ).all()
    )


def role_name(keys: list[str]) -> str:
    best = max(
        keys, key=lambda key: ROLES_BY_KEY[key].rank if key in ROLES_BY_KEY else -1, default=None
    )
    return ROLES_BY_KEY[best].name if best in ROLES_BY_KEY else "Member"


async def involvement(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, membership_id: uuid.UUID
) -> dict[uuid.UUID, str]:
    """Idea id -> how this person is part of it: owner, team or endorser (strongest wins)."""
    found: dict[uuid.UUID, str] = {}
    for idea_id in (
        await session.scalars(
            select(Idea.id).where(Idea.tenant_id == tenant_id, Idea.submitter_user_id == user_id)
        )
    ).all():
        found[idea_id] = "owner"
    team = select(ProjectCharter.idea_id).where(
        ProjectCharter.tenant_id == tenant_id,
        ProjectCharter.team_membership_ids.any(membership_id),
    )
    project_team = (
        select(Project.idea_id)
        .join(ProjectTeamMember, ProjectTeamMember.project_id == Project.id)
        .where(
            Project.tenant_id == tenant_id,
            ProjectTeamMember.user_id == user_id,
            ProjectTeamMember.status.in_(ACTIVE_TEAM_STATUSES),
        )
    )
    for statement in (team, project_team):
        for idea_id in (await session.scalars(statement)).all():
            found.setdefault(idea_id, "team")
    for idea_id in (
        await session.scalars(
            select(IdeaEndorsement.idea_id).where(
                IdeaEndorsement.tenant_id == tenant_id,
                IdeaEndorsement.endorser_user_id == user_id,
                IdeaEndorsement.status == "endorsed",
            )
        )
    ).all():
        found.setdefault(idea_id, "endorser")
    return found


async def _name(session: AsyncSession, item_id: uuid.UUID | None) -> str | None:
    if item_id is None:
        return None
    return await session.scalar(
        select(ConfigurationItem.name).where(ConfigurationItem.id == item_id)
    )


async def read_public_profile(
    tenant_id: uuid.UUID,
    viewer_id: uuid.UUID,
    viewer_roles: list[str],
    person_id: uuid.UUID,
    session: AsyncSession,
) -> PublicProfile:
    first_day = datetime.now(UTC).date() - timedelta(days=364)
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.user_id == person_id
            )
        )
        user = await session.get(User, person_id) if membership else None
        if membership is None or user is None:
            raise PersonNotFoundError
        keys = await role_keys(session, membership.id)
        settings = ProfileSettings.model_validate(user.profile_settings or {})

        organisation = await session.scalar(
            select(DirectorySource.name)
            .join(DirectoryEmployee, DirectoryEmployee.source_id == DirectorySource.id)
            .where(
                DirectoryEmployee.tenant_id == tenant_id,
                DirectoryEmployee.user_id == person_id,
                DirectoryEmployee.status == "active",
            )
            .limit(1)
        )
        last_session = await session.scalar(
            select(func.max(AuthSession.created_at)).where(
                AuthSession.tenant_id == tenant_id, AuthSession.user_id == person_id
            )
        )

        submitted_dates = (
            await session.scalars(
                select(Idea.submitted_at).where(
                    Idea.tenant_id == tenant_id,
                    Idea.submitter_user_id == person_id,
                    Idea.submitted_at >= datetime.combine(first_day, datetime.min.time(), UTC),
                )
            )
        ).all()
        per_day = Counter(value.date() for value in submitted_dates if value)

        standing = await standing_of(session, tenant_id, person_id, viewer_roles)
        start, end, _ = _period(standing.financial_year, "all")
        endorsements = int(
            await session.scalar(
                select(func.count())
                .select_from(IdeaEndorsement)
                .join(Idea, Idea.id == IdeaEndorsement.idea_id)
                .where(
                    IdeaEndorsement.tenant_id == tenant_id,
                    Idea.submitter_user_id == person_id,
                    IdeaEndorsement.status == "endorsed",
                    IdeaEndorsement.responded_at >= start,
                    IdeaEndorsement.responded_at < end,
                )
            )
            or 0
        )
        tally = standing.tally
        savings = None
        if settings.show_savings_on_profile and standing.ranked_by == "savings":
            savings = float(round(tally.savings, 2)) if tally else 0.0

        is_me = viewer_id == person_id
        shared: list[SharedIdea] = []
        my_ideas: list[ProfileActionIdea] = []
        can_request = False
        viewer_membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.user_id == viewer_id
            )
        )
        if not is_me and viewer_membership is not None:
            mine = await involvement(session, tenant_id, viewer_id, viewer_membership.id)
            theirs = await involvement(session, tenant_id, person_id, membership.id)
            both = [idea_id for idea_id in mine if idea_id in theirs]
            if both:
                for idea in (
                    await session.scalars(
                        select(Idea)
                        .where(Idea.tenant_id == tenant_id, Idea.id.in_(both))
                        .order_by(Idea.updated_at.desc())
                        .limit(20)
                    )
                ).all():
                    shared.append(
                        SharedIdea(
                            id=idea.id,
                            reference=idea.reference,
                            title=idea.title or "Untitled idea",
                            status=idea.status.value,
                            viewer_role=mine[idea.id],
                            person_role=theirs[idea.id],
                        )
                    )
            person_active = membership.status == MembershipStatus.ACTIVE
            can_request = can_contribute(viewer_roles) and person_active
            if can_request:
                my_ideas = await _action_ideas(
                    session, tenant_id, viewer_id, person_id, can_contribute(keys), theirs
                )

        return PublicProfile(
            user_id=user.id,
            display_name=user.display_name,
            email=user.email,
            role=role_name(keys),
            site=await _name(session, membership.site_id),
            department=await _name(session, membership.department_id),
            organisation=organisation,
            has_photo=user.avatar_data is not None,
            photo_version=int(user.avatar_updated_at.timestamp())
            if user.avatar_updated_at
            else None,
            last_signed_in_on=last_session.date() if last_session else None,
            active=membership.status == MembershipStatus.ACTIVE,
            is_me=is_me,
            contribution=PublicContribution(
                financial_year=standing.financial_year,
                submitted=tally.submitted if tally else 0,
                approved=tally.approved if tally else 0,
                implemented=tally.implemented if tally else 0,
                endorsements_received=endorsements,
                savings_lakhs=savings,
                calendar=[
                    ContributionDay(date=day, count=per_day[day])
                    for offset in range(365)
                    if (day := first_day + timedelta(days=offset))
                ],
            ),
            standing=PublicStanding(
                rank=standing.rank,
                people_ranked=standing.people_ranked,
                ranked_by=standing.ranked_by,
            ),
            shared_ideas=shared,
            my_ideas=my_ideas,
            can_request=can_request,
        )


async def _action_ideas(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    viewer_id: uuid.UUID,
    person_id: uuid.UUID,
    person_contributes: bool,
    person_involvement: dict[uuid.UUID, str],
) -> list[ProfileActionIdea]:
    ideas = (
        await session.scalars(
            select(Idea)
            .where(
                Idea.tenant_id == tenant_id,
                Idea.submitter_user_id == viewer_id,
                Idea.status.not_in(_CLOSED),
            )
            .order_by(Idea.updated_at.desc())
            .limit(MAX_ACTION_IDEAS)
        )
    ).all()
    if not ideas:
        return []
    ids = [idea.id for idea in ideas]
    asked = set(
        (
            await session.scalars(
                select(IdeaEndorsement.idea_id).where(
                    IdeaEndorsement.tenant_id == tenant_id,
                    IdeaEndorsement.idea_id.in_(ids),
                    IdeaEndorsement.endorser_user_id == person_id,
                )
            )
        ).all()
    )
    result = []
    for idea in ideas:
        endorse = _blocked_reason(idea)
        if endorse is None and idea.id in asked:
            endorse = "Already asked to endorse this idea."
        if endorse is None and not person_contributes:
            endorse = "Viewers can't endorse ideas."
        state = join_state_for(
            is_owner=False,
            is_member=person_involvement.get(idea.id) == "team",
            has_pending=False,
            joinable=idea.status in JOINABLE_STATUSES,
            may_contribute=person_contributes,
        )
        team = {
            "member": "Already on the team.",
            "closed": "Teams form once the idea is approved.",
            "not_allowed": "Viewers can't join improvement teams.",
        }.get(state)
        result.append(
            ProfileActionIdea(
                id=idea.id,
                reference=idea.reference,
                title=idea.title or "Untitled idea",
                status=idea.status.value,
                endorse_blocked=endorse,
                team_blocked=team,
            )
        )
    return result


async def invite_to_team(
    tenant_id: uuid.UUID,
    viewer_id: uuid.UUID,
    viewer_roles: list[str],
    person_id: uuid.UUID,
    idea_id: uuid.UUID,
    settings: Settings,
    session: AsyncSession,
) -> str:
    """Add a colleague to the team of one of the viewer's own approved ideas.

    Before the charter is submitted they join the charter team (and are invited to the
    project with everyone else when it's submitted). Once the project exists they get the
    usual project invitation, which they accept or decline.
    """
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        if not can_contribute(viewer_roles) or viewer_id == person_id:
            raise TeamInviteError("You can't invite this person.")
        idea = await session.scalar(
            select(Idea).where(Idea.tenant_id == tenant_id, Idea.id == idea_id).with_for_update()
        )
        if idea is None or idea.submitter_user_id != viewer_id:
            raise TeamInviteError("Choose one of your own ideas.")
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id,
                Membership.user_id == person_id,
                Membership.status == MembershipStatus.ACTIVE,
            )
        )
        user = await session.get(User, person_id) if membership else None
        if membership is None or user is None:
            raise PersonNotFoundError
        if not can_contribute(await role_keys(session, membership.id)):
            raise TeamInviteError("Viewers can't join improvement teams.")
        theirs = await involvement(session, tenant_id, person_id, membership.id)
        if theirs.get(idea.id) == "team":
            raise TeamInviteError("They're already on this team.")
        if idea.status not in JOINABLE_STATUSES:
            raise TeamInviteError("Teams form once the idea is approved.")
        if idea.status == IdeaStatus.CHARTER_SUBMITTED:
            project = await session.scalar(
                select(Project).where(Project.tenant_id == tenant_id, Project.idea_id == idea.id)
            )
            if project is None:
                raise TeamInviteError("The project for this idea could not be found.")
            tenant = await session.get(Tenant, tenant_id)
            await assign_project_team(
                session,
                settings=settings,
                tenant_id=tenant_id,
                tenant_name=tenant.name if tenant else "your organisation",
                tenant_slug=tenant.slug if tenant else "",
                project=project,
                idea=idea,
                members=[(membership, user)],
            )
            outcome = "invited"
        else:
            charter = await session.scalar(
                select(ProjectCharter)
                .where(ProjectCharter.tenant_id == tenant_id, ProjectCharter.idea_id == idea.id)
                .with_for_update()
            )
            if charter is None:
                charter = ProjectCharter(tenant_id=tenant_id, idea_id=idea.id)
                session.add(charter)
            charter.team_membership_ids = [*(charter.team_membership_ids or []), membership.id]
            names = list(charter.team_members or [])
            if user.display_name not in names:
                charter.team_members = [*names, user.display_name]
            outcome = "added_to_charter"
        record_audit_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=viewer_id,
            subject_user_id=person_id,
            event_type="idea.team_invited",
            entity_type="idea",
            entity_id=idea.id,
            entity_reference=idea.reference,
            summary=f"Invited {user.display_name} to the team for {idea.reference}.",
            details={"outcome": outcome, "from": "profile"},
        )
        return outcome


async def read_own_overview(
    tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str], session: AsyncSession
) -> OwnOverview:
    async with session.begin():
        await apply_tenant_to_transaction(session, tenant_id)
        user = await session.get(User, user_id)
        membership = await session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant_id, Membership.user_id == user_id
            )
        )
        if user is None or membership is None:
            raise PersonNotFoundError
        settings = ProfileSettings.model_validate(user.profile_settings or {})
        standing = await standing_of(session, tenant_id, user_id, roles)
        start, end, _ = _period(standing.financial_year, "all")

        async def count(statement) -> int:
            return int(await session.scalar(statement) or 0)

        drafts = await count(
            select(func.count())
            .select_from(Idea)
            .where(
                Idea.tenant_id == tenant_id,
                Idea.submitter_user_id == user_id,
                Idea.status == IdeaStatus.DRAFT,
            )
        )
        endorsement_requests = await count(
            select(func.count())
            .select_from(IdeaEndorsement)
            .where(
                IdeaEndorsement.tenant_id == tenant_id,
                IdeaEndorsement.endorser_user_id == user_id,
                IdeaEndorsement.status == "requested",
            )
        )
        join_requests = await count(
            select(func.count())
            .select_from(IdeaJoinRequest)
            .join(Idea, Idea.id == IdeaJoinRequest.idea_id)
            .where(
                IdeaJoinRequest.tenant_id == tenant_id,
                Idea.submitter_user_id == user_id,
                IdeaJoinRequest.status == "pending",
            )
        )
        endorsements_given = await count(
            select(func.count())
            .select_from(IdeaEndorsement)
            .where(
                IdeaEndorsement.tenant_id == tenant_id,
                IdeaEndorsement.endorser_user_id == user_id,
                IdeaEndorsement.status == "endorsed",
                IdeaEndorsement.responded_at >= start,
                IdeaEndorsement.responded_at < end,
            )
        )
        last_session = await session.scalar(
            select(func.max(AuthSession.created_at)).where(
                AuthSession.tenant_id == tenant_id, AuthSession.user_id == user_id
            )
        )
        roles_by_idea = await involvement(session, tenant_id, user_id, membership.id)
        work: list[MyWork] = []
        if roles_by_idea:
            rows = (
                await session.execute(
                    select(Idea, Project.id, Project.reference, Project.status)
                    .outerjoin(Project, Project.idea_id == Idea.id)
                    .where(Idea.tenant_id == tenant_id, Idea.id.in_(list(roles_by_idea)))
                    .order_by(Idea.updated_at.desc())
                    .limit(100)
                )
            ).all()
            for idea, project_id, project_reference, project_status in rows:
                work.append(
                    MyWork(
                        idea_id=idea.id,
                        reference=idea.reference,
                        title=idea.title or "Untitled idea",
                        status=idea.status.value,
                        role=roles_by_idea[idea.id],
                        project_id=project_id,
                        project_reference=project_reference,
                        project_status=project_status,
                        updated_at=idea.updated_at,
                    )
                )
        tally = standing.tally
        return OwnOverview(
            savings_lakhs=float(round(tally.savings, 2)) if tally else 0.0,
            savings_public=settings.show_savings_on_profile,
            drafts=drafts,
            endorsement_requests=endorsement_requests,
            join_requests=join_requests,
            endorsements_given=endorsements_given,
            last_signed_in_at=last_session,
            work=work,
        )
