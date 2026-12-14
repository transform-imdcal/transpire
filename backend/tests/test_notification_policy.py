from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.domains.communications.admin import SAMPLE_SUBJECTS
from app.domains.communications.policy import (
    CATALOG,
    NotificationPolicy,
    NotificationRule,
    TypeSetting,
    delivery_decision,
    fill,
)
from app.domains.communications.previews import render_preview
from app.domains.communications.services import SUPPORTED_TEMPLATES
from app.domains.ideas.notification_rules import digest_due
from app.domains.profiles.schemas import ProfileSettings


def test_every_catalogued_email_has_a_template_and_previews() -> None:
    for kind in CATALOG:
        assert kind.key in SUPPORTED_TEMPLATES
        rendered = render_preview(
            kind.key,
            SAMPLE_SUBJECTS.get(kind.key, kind.label),
            tenant_name="Example Industries",
            public_app_url="https://example.test",
            custom_intro="Hello {first_name} from {workspace}.",
        )
        assert "Hello Avery from Example Industries." in rendered["html_body"]
        assert rendered["text_body"].strip()


def test_policy_turns_emails_off_and_respects_opt_outs() -> None:
    policy = NotificationPolicy(
        types={
            "comment_posted": TypeSetting(enabled=False),
            "approval_request": TypeSetting(
                opt_out_allowed=False, subject="Decide {idea_reference}"
            ),
        }
    )
    assert not delivery_decision(policy, "comment_posted", {}, {}).send
    # Mandatory: the old blanket switch no longer stops approval requests.
    decision = delivery_decision(
        policy, "approval_request", {"idea_reference": "IDEA-1"}, {"email_approval_updates": False}
    )
    assert decision.send and decision.subject == "Decide IDEA-1"
    # Default opt-out allowed: per-type choice, and the old switch, both count.
    assert not delivery_decision(
        policy, "idea_rejected", {}, {"email_opt_outs": ["idea_rejected"]}
    ).send
    assert not delivery_decision(
        policy, "approval_overdue", {}, {"email_approval_updates": False}
    ).send
    assert delivery_decision(policy, "idea_rejected", {}, {}).send


def test_security_emails_are_locked_on() -> None:
    policy = NotificationPolicy(types={"password_reset": TypeSetting(enabled=False)})
    assert delivery_decision(
        policy, "password_reset", {}, {"email_opt_outs": ["password_reset"]}
    ).send


def test_placeholders_fill_known_words_and_keep_the_rest() -> None:
    assert (
        fill(
            "Hi {first_name}, {idea_reference} {unknown}",
            {"recipient_name": "Avery Morgan", "idea_reference": "IDEA-7"},
        )
        == "Hi Avery, IDEA-7 {unknown}"
    )


def test_rules_validate_what_they_need() -> None:
    with pytest.raises(ValidationError):
        NotificationRule(name="Updates", trigger="event", events=[])
    with pytest.raises(ValidationError):
        NotificationRule(name="Group digest", audience="group")
    with pytest.raises(ValidationError):
        NotificationPolicy(types={"nope": TypeSetting()})
    assert ProfileSettings(
        email_opt_outs=["idea_rejected", "nope", "idea_rejected"]
    ).email_opt_outs == ["idea_rejected"]


def test_digest_is_due_once_a_week_at_the_hour() -> None:
    rule = NotificationRule(name="Weekly", frequency="weekly", weekday=0, hour=9)
    monday_8 = datetime(2026, 12, 14, 2, 30, tzinfo=UTC)  # 08:00 IST
    monday_10 = datetime(2026, 12, 14, 4, 30, tzinfo=UTC)  # 10:00 IST
    tuesday = datetime(2026, 12, 15, 4, 30, tzinfo=UTC)
    assert not digest_due(rule, None, monday_8)
    assert digest_due(rule, None, monday_10)
    assert not digest_due(rule, monday_10, monday_10.replace(hour=10))
    assert not digest_due(rule, None, tuesday)
    daily = NotificationRule(name="Daily", frequency="daily", hour=9)
    assert digest_due(daily, monday_10, tuesday)
