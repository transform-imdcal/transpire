"""Workspace guide states: turn off, delete and restore, kept apart from other settings."""

from types import SimpleNamespace
from typing import cast

from app.domains.learning.availability import guide_hidden, guide_states, set_guide_state
from app.domains.tenants.models import Tenant


def _tenant(settings: dict[str, object] | None = None) -> Tenant:
    return cast(Tenant, SimpleNamespace(settings=settings))


def test_guides_are_on_until_an_admin_changes_them() -> None:
    tenant = _tenant({"notifications": {"keep": True}})
    assert guide_states(tenant) == {}
    assert not guide_hidden(tenant, "submit-an-idea")
    assert not guide_hidden(None, "submit-an-idea")


def test_turn_off_delete_and_restore() -> None:
    tenant = _tenant({"notifications": {"keep": True}})
    assert set_guide_state(tenant, "submit-an-idea", "off") == "on"
    assert guide_hidden(tenant, "submit-an-idea")
    assert set_guide_state(tenant, "submit-an-idea", "deleted") == "off"
    assert guide_states(tenant) == {"submit-an-idea": "deleted"}
    assert set_guide_state(tenant, "submit-an-idea", "on") == "deleted"
    assert guide_states(tenant) == {}
    assert tenant.settings["notifications"] == {"keep": True}


def test_unknown_guides_and_values_are_ignored() -> None:
    tenant = _tenant({"learning_guides": {"submit-an-idea": "bogus", "no-such-guide": "off"}})
    assert guide_states(tenant) == {}
    assert guide_states(_tenant({"learning_guides": ["not", "a", "dict"]})) == {}
