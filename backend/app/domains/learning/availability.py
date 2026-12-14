"""Which Learning Center guides a workspace has turned off or deleted.

Guides ship with the app and are shared by every workspace, so "delete" removes a guide from this
workspace only; admins can restore it. Stored in tenant.settings["learning_guides"].
"""

from app.domains.learning.catalog import GUIDES
from app.domains.tenants.models import Tenant

SETTINGS_KEY = "learning_guides"
HIDDEN = ("off", "deleted")


def guide_states(tenant: Tenant | None) -> dict[str, str]:
    raw = (tenant.settings or {}).get(SETTINGS_KEY) if tenant else None
    if not isinstance(raw, dict):
        return {}
    return {slug: state for slug, state in raw.items() if slug in GUIDES and state in HIDDEN}


def set_guide_state(tenant: Tenant, slug: str, state: str) -> str:
    """Store the new state and return the previous one."""
    states = guide_states(tenant)
    before = states.get(slug, "on")
    if state == "on":
        states.pop(slug, None)
    else:
        states[slug] = state
    tenant.settings = {**(tenant.settings or {}), SETTINGS_KEY: states}
    return before


def guide_hidden(tenant: Tenant | None, slug: str) -> bool:
    return guide_states(tenant).get(slug) in HIDDEN
