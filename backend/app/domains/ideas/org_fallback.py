"""An idea's site for reporting: its own, else its submitter's current site.

Ideas saved without a site are filled from HR by ``directory.org_sync``, but reports must not
depend on when that last ran: they read the submitter's site whenever the idea has none.
"""

from sqlalchemy import ColumnElement, func, select

from app.domains.ideas.models import Idea
from app.domains.identity.models import Membership


def effective_site_id() -> ColumnElement:
    submitter_site = (
        select(Membership.site_id)
        .where(
            Membership.tenant_id == Idea.tenant_id,
            Membership.user_id == Idea.submitter_user_id,
        )
        .limit(1)
        .scalar_subquery()
    )
    return func.coalesce(Idea.site_id, submitter_site)


__all__ = ["effective_site_id"]
