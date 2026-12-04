"""Who may open a project and its charter.

Projects and charters are working records, not public: only the people involved see them.
Involved means the idea's owner, anyone assigned to approve it, the charter's leader or sponsor,
and the project team (invited or accepted). Workspace Admins also see every project, because they
run the portfolio and validate benefits.
"""

import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.ideas.models import Idea, IdeaApprovalStage, ProjectCharter
from app.domains.identity.access import is_workspace_admin
from app.domains.projects.models import Project, ProjectTeamMember

ACTIVE_TEAM_STATUSES = ("invited", "accepted")


async def involved_idea_ids(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> set[uuid.UUID]:
    """Ideas this person owns, was asked to approve, leads or sponsors, or works on as team."""
    owned = select(Idea.id).where(Idea.tenant_id == tenant_id, Idea.submitter_user_id == user_id)
    approving = select(IdeaApprovalStage.idea_id).where(
        IdeaApprovalStage.tenant_id == tenant_id, IdeaApprovalStage.assignee_user_id == user_id
    )
    chartered = select(ProjectCharter.idea_id).where(
        ProjectCharter.tenant_id == tenant_id,
        or_(ProjectCharter.leader_user_id == user_id, ProjectCharter.sponsor_user_id == user_id),
    )
    team = (
        select(Project.idea_id)
        .join(ProjectTeamMember, ProjectTeamMember.project_id == Project.id)
        .where(
            ProjectTeamMember.tenant_id == tenant_id,
            ProjectTeamMember.user_id == user_id,
            ProjectTeamMember.status.in_(ACTIVE_TEAM_STATUSES),
        )
    )
    ids: set[uuid.UUID] = set()
    for statement in (owned, approving, chartered, team):
        ids.update((await session.scalars(statement)).all())
    return ids


async def is_involved_in_idea(
    session: AsyncSession, tenant_id: uuid.UUID, idea_id: uuid.UUID, user_id: uuid.UUID
) -> bool:
    return idea_id in await involved_idea_ids(session, tenant_id, user_id)


async def visible_idea_ids(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, roles: list[str]
) -> set[uuid.UUID] | None:
    """Ideas whose project and charter this person may open; ``None`` means all of them."""
    if is_workspace_admin(roles):
        return None
    return await involved_idea_ids(session, tenant_id, user_id)
