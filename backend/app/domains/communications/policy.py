"""The workspace's notification policy: which emails go out, who may opt out, the wording,
reminder timing and the administrator's own notification rules.

Stored in the tenant settings under ``notifications``. Every email is checked against it once,
when the outbox delivers it (``delivery_decision``), so senders never need to know about it.
Sign-in and security emails are locked on: an administrator can't stop them, and nobody can
opt out of them.
"""

import re
import uuid
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.domains.tenants.models import Tenant

SETTINGS_KEY = "notifications"
STATE_KEY = "notification_rule_state"

Group = Literal["approvals", "ideas", "projects", "rules", "account"]


@dataclass(frozen=True)
class NotificationType:
    key: str
    group: Group
    label: str
    description: str
    audience: str
    locked: bool = False
    opt_out_allowed: bool = True
    # The profile switch that covered this email before per-type choices existed.
    legacy_preference: str | None = None


APPROVAL = "email_approval_updates"
IDEA = "email_idea_updates"

CATALOG: tuple[NotificationType, ...] = (
    NotificationType(
        "approval_request",
        "approvals",
        "Approval needed",
        "A step of the route is waiting for this person's decision, including delegated, added, returned and reopened tasks.",
        "Approvers",
        opt_out_allowed=False,
        legacy_preference=APPROVAL,
    ),
    NotificationType(
        "approval_withdrawn",
        "approvals",
        "Approval no longer needed",
        "Someone else decided first, or the route changed.",
        "Approvers",
        legacy_preference=APPROVAL,
    ),
    NotificationType(
        "approval_overdue",
        "approvals",
        "Overdue reminder",
        "The decision is past its response time.",
        "Approvers",
        legacy_preference=APPROVAL,
    ),
    NotificationType(
        "approval_escalation",
        "approvals",
        "Stuck approval escalation",
        "The last reminder went unanswered.",
        "Approver's reporting manager, else Workspace Admins",
        opt_out_allowed=False,
    ),
    NotificationType(
        "comment_request",
        "approvals",
        "Asked to comment",
        "A step asks colleagues for their view before the approver decides.",
        "People notified for comments",
        legacy_preference=APPROVAL,
    ),
    NotificationType(
        "idea_submission_confirmation",
        "ideas",
        "Idea submitted",
        "Confirms the idea was received and is in review.",
        "Submitter",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "idea_needs_correction",
        "ideas",
        "Correction requested",
        "An approver sent the idea back to the submitter.",
        "Submitter",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "idea_rejected",
        "ideas",
        "Idea rejected",
        "An approver rejected the idea.",
        "Submitter",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "idea_reclassified",
        "ideas",
        "Idea reclassified",
        "A Workspace Admin changed the idea's type, site, department or category.",
        "Idea owner",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "comment_posted",
        "ideas",
        "New comment",
        "Someone commented on an idea the person follows.",
        "Submitter and reviewers",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "endorsement_request",
        "ideas",
        "Endorsement request",
        "The idea owner asked for support.",
        "People asked to endorse",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "project_charter_ready",
        "projects",
        "Charter to complete",
        "The idea is approved and its project charter can be written.",
        "Idea owner",
        legacy_preference=IDEA,
    ),
    NotificationType(
        "project_team_invitation",
        "projects",
        "Project team invitation",
        "Someone was invited to a project team.",
        "Invited person",
    ),
    NotificationType(
        "check_in_reminder",
        "projects",
        "Check-in reminder",
        "A Workspace Admin nudges people who haven't signed in for a while.",
        "People chosen by an admin",
    ),
    NotificationType(
        "notification_update",
        "rules",
        "Rule: instant update",
        "Sent by your own notification rules when something happens.",
        "Set in each rule",
    ),
    NotificationType(
        "notification_digest",
        "rules",
        "Rule: digest",
        "Daily or weekly summary from your own notification rules.",
        "Set in each rule",
    ),
    NotificationType(
        "invitation",
        "account",
        "Workspace invitation",
        "Joining the workspace.",
        "Invited person",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "password_reset",
        "account",
        "Password reset",
        "A password reset link.",
        "Account owner",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "account_security",
        "account",
        "Account security alert",
        "Password and sign-in changes.",
        "Account owner",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "role_changed",
        "account",
        "Role changed",
        "The person's access changed.",
        "The person",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "privileged_role_granted",
        "account",
        "Elevated access granted",
        "Someone got admin access.",
        "Workspace Owners",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "sso_migration",
        "account",
        "Microsoft sign-in switch",
        "The workspace moves to Microsoft sign-in.",
        "Everyone",
        locked=True,
        opt_out_allowed=False,
    ),
    NotificationType(
        "sso_recovery",
        "account",
        "Sign-in recovery",
        "Emergency access while Microsoft sign-in is down.",
        "Workspace Owners",
        locked=True,
        opt_out_allowed=False,
    ),
)
BY_KEY = {item.key: item for item in CATALOG}

# Words an administrator can use in a subject or intro; others are left as typed.
PLACEHOLDERS = {
    "first_name": "Recipient's first name",
    "idea_reference": "Idea reference, e.g. IDEA-FY2627-AHD-0042",
    "idea_title": "Idea title",
    "submitter_name": "Who submitted the idea",
    "stage_name": "Approval step",
    "workspace": "Workspace name",
}
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


def fill(text: str, data: dict[str, object]) -> str:
    values = {
        "first_name": str(data.get("recipient_name") or "there").split(" ")[0],
        "workspace": data.get("tenant_name"),
        **{key: data.get(key) for key in PLACEHOLDERS if key in data},
    }

    def replace(match: re.Match[str]) -> str:
        value = values.get(match.group(1))
        return str(value) if value not in (None, "") else match.group(0)

    return _PLACEHOLDER.sub(replace, text)


# --------------------------------------------------------------------------- the stored policy

TriggerEvent = Literal[
    "idea_submitted",
    "idea_approved",
    "idea_rejected",
    "charter_submitted",
    "milestone_updated",
    "benefits_submitted",
]
EVENT_LABELS: dict[str, str] = {
    "idea_submitted": "An idea is submitted",
    "idea_approved": "An idea is fully approved",
    "idea_rejected": "An idea is rejected",
    "charter_submitted": "A project charter is submitted",
    "milestone_updated": "A project milestone is updated",
    "benefits_submitted": "Monthly benefits are submitted",
}
Audience = Literal["hod", "reporting_manager", "group", "people", "admins"]
RuleField = Literal[
    "idea_type", "project_category", "impacts", "site_id", "department_id", "category_id"
]


class TypeSetting(BaseModel):
    enabled: bool = True
    opt_out_allowed: bool = True
    subject: str = Field(default="", max_length=200)
    intro: str = Field(default="", max_length=1000)


class ReminderPolicy(BaseModel):
    """Overdue approvals: first reminder at the due time, then every ``every_hours``."""

    every_hours: int = Field(default=24, ge=4, le=168)
    max_reminders: int = Field(default=3, ge=1, le=10)
    escalate_to: Literal["manager_then_admins", "admins", "none"] = "manager_then_admins"


class RuleFilter(BaseModel):
    field: RuleField
    operator: Literal["is_any_of", "is_none_of"] = "is_any_of"
    values: list[str] = Field(min_length=1, max_length=100)


class NotificationRule(BaseModel):
    """An administrator's own rule, e.g. "each HoD gets a weekly list of their people's work"."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex[:12], pattern=r"^[a-z0-9]{6,32}$")
    name: str = Field(min_length=2, max_length=120)
    enabled: bool = True
    trigger: Literal["event", "digest"] = "digest"
    events: list[TriggerEvent] = Field(default_factory=list, max_length=6)
    frequency: Literal["daily", "weekly"] = "weekly"
    weekday: int = Field(default=0, ge=0, le=6)  # Monday = 0
    hour: int = Field(default=9, ge=0, le=23)  # workspace time (IST)
    audience: Audience = "hod"
    group_id: uuid.UUID | None = None
    membership_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    include: list[
        Literal["ideas_in_review", "ideas_approved", "projects_active", "projects_done"]
    ] = Field(default_factory=lambda: ["ideas_in_review", "projects_active"], max_length=4)
    match: Literal["all", "any"] = "all"
    filters: list[RuleFilter] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _complete(self) -> "NotificationRule":
        if self.trigger == "event" and not self.events:
            raise ValueError(f"“{self.name}”: choose at least one event.")
        if self.trigger == "digest" and not self.include:
            raise ValueError(f"“{self.name}”: choose what the digest lists.")
        if self.audience == "group" and self.group_id is None:
            raise ValueError(f"“{self.name}”: choose a user group.")
        if self.audience == "people" and not self.membership_ids:
            raise ValueError(f"“{self.name}”: choose at least one person.")
        return self


class NotificationPolicy(BaseModel):
    types: dict[str, TypeSetting] = Field(default_factory=dict)
    reminders: ReminderPolicy = Field(default_factory=ReminderPolicy)
    rules: list[NotificationRule] = Field(default_factory=list, max_length=50)

    @field_validator("types")
    @classmethod
    def _known(cls, value: dict[str, TypeSetting]) -> dict[str, TypeSetting]:
        unknown = sorted(set(value) - set(BY_KEY))
        if unknown:
            raise ValueError(f"Unknown email types: {', '.join(unknown)}.")
        return value

    @model_validator(mode="after")
    def _unique_rules(self) -> "NotificationPolicy":
        if len({rule.id for rule in self.rules}) != len(self.rules):
            raise ValueError("Two rules share an id.")
        return self

    def setting(self, key: str) -> TypeSetting:
        """The effective setting: locked types are always on and can't be opted out of."""
        kind = BY_KEY.get(key)
        stored = self.types.get(key)
        if kind is None:
            return TypeSetting()
        if stored is None:
            stored = TypeSetting(opt_out_allowed=kind.opt_out_allowed)
        if kind.locked:
            return TypeSetting(
                enabled=True, opt_out_allowed=False, subject=stored.subject, intro=stored.intro
            )
        return stored


def load_policy(tenant: Tenant | None) -> NotificationPolicy:
    raw = (tenant.settings or {}).get(SETTINGS_KEY) if tenant else None
    if not isinstance(raw, dict):
        return NotificationPolicy()
    try:
        return NotificationPolicy.model_validate(raw)
    except ValueError:
        # A hand-edited or outdated value never stops email; fall back to the defaults.
        return NotificationPolicy()


def store_policy(tenant: Tenant, policy: NotificationPolicy) -> None:
    tenant.settings = {**(tenant.settings or {}), SETTINGS_KEY: policy.model_dump(mode="json")}


# --------------------------------------------------------------------------- per-person choices


def opted_out(profile_settings: dict[str, object] | None, key: str) -> bool:
    """Whether the person turned this email off in their profile (old switches still count)."""
    settings = profile_settings or {}
    chosen = settings.get("email_opt_outs")
    if isinstance(chosen, list) and key in chosen:
        return True
    kind = BY_KEY.get(key)
    return bool(kind and kind.legacy_preference and settings.get(kind.legacy_preference) is False)


@dataclass
class DeliveryDecision:
    send: bool
    reason: str = ""
    subject: str | None = None
    intro: str | None = None


def delivery_decision(
    policy: NotificationPolicy,
    template_key: str,
    data: dict[str, object],
    profile_settings: dict[str, object] | None,
) -> DeliveryDecision:
    setting = policy.setting(template_key)
    if not setting.enabled:
        return DeliveryDecision(False, "Turned off by a Workspace Admin")
    if setting.opt_out_allowed and opted_out(profile_settings, template_key):
        return DeliveryDecision(False, "The recipient turned this email off")
    return DeliveryDecision(
        True,
        subject=fill(setting.subject, data) if setting.subject.strip() else None,
        intro=fill(setting.intro, data) if setting.intro.strip() else None,
    )
