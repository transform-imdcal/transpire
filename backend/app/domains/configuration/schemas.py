import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

ConfigurationKind = Literal[
    "site", "department", "category", "subcategory", "process_area", "capex_subtype"
]


def _check_guidance(value: dict[str, str] | None) -> dict[str, str] | None:
    if value is None:
        return value
    if len(value) > 20 or any(len(k) > 40 or len(v) > 1000 for k, v in value.items()):
        raise ValueError("Guidance holds at most 20 short entries of 1000 characters each.")
    return value


def _check_short_code(value: str | None) -> str | None:
    if value is None:
        return value
    value = value.strip().upper()
    if not re.fullmatch(r"[A-Z0-9]{2,6}", value):
        raise ValueError("Use 2 to 6 letters or numbers for the site's reference code.")
    return value


MAX_HR_NAMES = 100


def _check_hr_names(values: list[str] | None) -> list[str] | None:
    """Sites' HR locations: exact texts or patterns with * and ?, unique ignoring case."""
    if values is None:
        return values
    cleaned: list[str] = []
    seen: set[str] = set()
    for value in values:
        name = " ".join(str(value).split())
        if not name:
            continue
        if len(name) > 160:
            raise ValueError("An HR location is at most 160 characters.")
        if "[" in name or "]" in name:
            raise ValueError("HR locations can use * and ? as wildcards, but not [ or ].")
        if ("*" in name or "?" in name) and not re.search(r"[0-9A-Za-z]", name):
            raise ValueError("A pattern needs at least one letter or number, like neou_*.")
        if name.casefold() not in seen:
            seen.add(name.casefold())
            cleaned.append(name)
    if len(cleaned) > MAX_HR_NAMES:
        raise ValueError(f"A site can have at most {MAX_HR_NAMES} HR locations.")
    return cleaned


def _check_country(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = " ".join(value.split())
    if cleaned and len(cleaned) < 2:
        raise ValueError("Enter the country's name, e.g. India.")
    return cleaned


class ConfigurationItemCreate(BaseModel):
    code: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=160)
    parent_id: uuid.UUID | None = None
    site_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    applies_to_all_sites: bool = False
    sort_order: int = Field(default=0, ge=0, le=10000)
    guidance: dict[str, str] = Field(default_factory=dict)
    # Sites only: the code in idea references. Left out, one is made from the name.
    short_code: str | None = None
    # Sites only: HR locations that place people here, exact or patterns such as neou_*.
    hr_names: list[str] = Field(default_factory=list, max_length=MAX_HR_NAMES * 2)
    # Sites only: the country, for department-head rules.
    country: str | None = Field(default=None, max_length=80)

    _guidance = field_validator("guidance")(_check_guidance)
    _short_code = field_validator("short_code")(_check_short_code)
    _hr_names = field_validator("hr_names")(_check_hr_names)
    _country = field_validator("country")(_check_country)


class ConfigurationItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    # Sites and departments only: the internal code. Ideas and rules refer to the record's id,
    # so renaming the code changes nothing else.
    code: str | None = Field(
        default=None, min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:_[a-z0-9]+)*$"
    )
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=10000)
    guidance: dict[str, str] | None = None
    site_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    applies_to_all_sites: bool | None = None
    short_code: str | None = None
    hr_names: list[str] | None = Field(default=None, max_length=MAX_HR_NAMES * 2)
    # Sites only. An empty string clears it.
    country: str | None = Field(default=None, max_length=80)

    _guidance = field_validator("guidance")(_check_guidance)
    _short_code = field_validator("short_code")(_check_short_code)
    _hr_names = field_validator("hr_names")(_check_hr_names)
    _country = field_validator("country")(_check_country)


class ConfigurationItemSummary(BaseModel):
    id: uuid.UUID
    kind: str
    code: str
    short_code: str | None = None
    name: str
    parent_id: uuid.UUID | None
    site_ids: list[uuid.UUID] = Field(default_factory=list)
    applies_to_all_sites: bool = False
    is_active: bool
    sort_order: int
    guidance: dict[str, object]
    hr_names: list[str] = Field(default_factory=list)
    country: str | None = None


class SiteGroupCommand(BaseModel):
    """Sites to fold into the target site: their people, ideas and HR locations move to it."""

    site_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class SiteGroupSource(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    people: int
    ideas: int
    charters: int


class SiteGroupResult(BaseModel):
    target_id: uuid.UUID
    target_name: str
    applied: bool
    sources: list[SiteGroupSource]
    people: int
    ideas: int
    charters: int
    department_links: int
    workflow_versions: int
    hr_names_added: list[str]


StageSource = Literal["dynamic", "group", "person"]
# hod: the HR file's HoD column (in practice the functional head). department_head: the head
# kept on Approvals → Department heads, for the submitter's department or a named one.
DynamicRelationship = Literal["reporting_manager", "hod", "department_head"]
# any: first approver decides. round_robin: one approver, in rotation.
# all_sequential: everyone, one after another. all_parallel: everyone, at the same time.
StageMode = Literal["any", "round_robin", "all_sequential", "all_parallel"]
# skip: move on to the next step. fallback_group: send to another group.
# fallback_admin: send to a Workspace Admin (how pre-builder contracts behaved).
UnresolvedRule = Literal["skip", "fallback_group", "fallback_admin"]
# Who else is emailed the idea and asked for comments when the step starts.
NotifyKind = Literal["none", "group", "hods_same_location", "hods_all"]
GroupPurpose = Literal["approval", "notification"]


class WorkflowStageCreate(BaseModel):
    """One step drawn in the workflow builder."""

    key: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:_[a-z0-9]+)*$")
    name: str = Field(min_length=2, max_length=160)
    source: StageSource = "group"
    relationship: DynamicRelationship | None = None
    # Department head steps only: a named department (e.g. Finance); empty means the
    # submitter's own department.
    department_id: uuid.UUID | None = None
    group_id: uuid.UUID | None = None
    assignee_membership_id: uuid.UUID | None = None
    mode: StageMode = "any"
    on_unresolved: UnresolvedRule = "skip"
    fallback_group_id: uuid.UUID | None = None
    skip_if_same_as_previous: bool = True
    notify_kind: NotifyKind = "none"
    notify_group_id: uuid.UUID | None = None
    sla_hours: int = Field(default=48, ge=1, le=8760)
    required: bool = True
    # Runs at the same time as the step before it. Consecutive parallel steps form one
    # level; the route moves on when every step in the level is complete.
    parallel_with_previous: bool = False

    @model_validator(mode="before")
    @classmethod
    def infer_source(cls, data: object) -> object:
        # Pre-builder clients send only an assignee: that is a single-person step.
        if isinstance(data, dict) and not data.get("source") and data.get("assignee_membership_id"):
            return {**data, "source": "person"}
        return data

    @model_validator(mode="after")
    def complete_for_source(self) -> "WorkflowStageCreate":
        if self.source == "dynamic" and self.relationship is None:
            raise ValueError(
                f"{self.name}: choose Reporting manager, Functional head or Department head."
            )
        if self.relationship != "department_head" or self.source != "dynamic":
            self.department_id = None
        if self.source == "dynamic":
            # Reporting manager and HoD steps are always skipped when nobody is found.
            self.on_unresolved = "skip"
            self.fallback_group_id = None
        if self.source == "group" and self.group_id is None:
            raise ValueError(f"{self.name}: choose an approver group.")
        if self.source == "person" and self.assignee_membership_id is None:
            raise ValueError(f"{self.name}: choose a person.")
        if self.on_unresolved == "fallback_group" and self.fallback_group_id is None:
            raise ValueError(f"{self.name}: choose the fallback group.")
        if self.source != "dynamic" and self.on_unresolved != "fallback_group":
            self.fallback_group_id = None
        if (
            self.source == "group"
            and self.on_unresolved == "fallback_group"
            and self.fallback_group_id == self.group_id
        ):
            raise ValueError(
                f"{self.name}: the fallback group must differ from the approval group."
            )
        if self.source != "group":
            # Only a group has several people to arrange.
            self.mode = "any"
        if self.notify_kind == "group" and self.notify_group_id is None:
            raise ValueError(f"{self.name}: choose the group to notify.")
        return self


class WorkflowStage(WorkflowStageCreate):
    """A stored step, with display names resolved for the admin console."""

    approver_role: str = "assigned_member"
    group_name: str | None = None
    fallback_group_name: str | None = None
    notify_group_name: str | None = None
    assignee_name: str | None = None
    assignee_email: EmailStr | None = None
    assignee_status: Literal["active", "pending"] | None = None

    @model_validator(mode="after")
    def complete_for_source(self) -> "WorkflowStage":
        # Stored history is shown as recorded, even when a group was later removed.
        return self


def _normalise_stages(stages: list[WorkflowStageCreate]) -> list[WorkflowStageCreate]:
    if len({stage.key for stage in stages}) != len(stages):
        raise ValueError("Workflow stage keys must be unique.")
    if stages:
        stages[0].parallel_with_previous = False  # Nothing runs before the first step.
    return stages


ConditionField = Literal[
    "idea_type", "project_category", "impacts", "site_id", "department_id", "category_id"
]


class FlowRule(BaseModel):
    """One test in a condition block, e.g. "Idea type is any of Project"."""

    field: ConditionField
    operator: Literal["is_any_of", "is_none_of"] = "is_any_of"
    values: list[str] = Field(min_length=1, max_length=100)


class FlowNode(BaseModel):
    """A step placed in the flow, or a condition block with Yes and No branches."""

    type: Literal["step", "condition"]
    key: str = Field(min_length=1, max_length=80)
    name: str = Field(default="", max_length=160)
    match: Literal["all", "any"] = "all"
    rules: list[FlowRule] = Field(default_factory=list, max_length=10)
    yes: list["FlowNode"] = Field(default_factory=list, max_length=40)
    no: list["FlowNode"] = Field(default_factory=list, max_length=40)


def _check_flow(stages: list[WorkflowStageCreate], flow: list[FlowNode]) -> None:
    from app.domains.ideas.route_flow import validate_flow

    if not flow:
        return
    problems = validate_flow(
        [node.model_dump(mode="json") for node in flow], [stage.key for stage in stages]
    )
    if problems:
        raise ValueError(problems[0])


class WorkflowVersionCreate(BaseModel):
    stages: list[WorkflowStageCreate] = Field(min_length=1, max_length=40)
    # Empty: every step runs, in order. Otherwise the order with condition blocks.
    flow: list[FlowNode] = Field(default_factory=list, max_length=40)

    @field_validator("stages")
    @classmethod
    def unique_stage_keys(cls, stages: list[WorkflowStageCreate]) -> list[WorkflowStageCreate]:
        return _normalise_stages(stages)

    @model_validator(mode="after")
    def flow_places_every_step(self) -> "WorkflowVersionCreate":
        _check_flow(self.stages, self.flow)
        return self


class WorkflowVersionUpdate(WorkflowVersionCreate):
    """Replace a draft's steps. ``expected_updated_at`` guards against overwriting a
    colleague's save made since the builder loaded the draft."""

    expected_updated_at: datetime | None = None


class WorkflowVersionSummary(BaseModel):
    id: uuid.UUID
    version: int
    status: str
    stages: list[WorkflowStage]
    flow: list[dict[str, object]] = Field(default_factory=list)
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime | None = None


class WorkflowSummary(BaseModel):
    id: uuid.UUID
    key: str
    name: str
    description: str
    is_active: bool
    versions: list[WorkflowVersionSummary]


class WorkflowAssigneeSummary(BaseModel):
    membership_id: uuid.UUID
    display_name: str
    email: EmailStr
    status: Literal["active", "pending"]


class ApproverGroupCommand(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    purpose: GroupPurpose = "approval"
    description: str = Field(default="", max_length=500)
    member_membership_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    is_active: bool = True

    @field_validator("member_membership_ids")
    @classmethod
    def unique_members(cls, members: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(members)) != len(members):
            raise ValueError("Each person can be in a group only once.")
        return members


class ApproverGroupMember(BaseModel):
    membership_id: uuid.UUID
    display_name: str
    email: str
    status: Literal["active", "pending", "unavailable"]


class ApproverGroupSummary(BaseModel):
    id: uuid.UUID
    name: str
    purpose: GroupPurpose
    description: str
    is_active: bool
    members: list[ApproverGroupMember]
    used_by_published_workflow: bool = False


class PreviewIdea(BaseModel):
    """A sample idea for the preview, so condition blocks pick a branch."""

    idea_type: Literal["kaizen", "project"] = "kaizen"
    project_category: str | None = Field(default=None, max_length=80)
    impacts: list[str] = Field(default_factory=list, max_length=5)
    site_id: uuid.UUID | None = None
    department_id: uuid.UUID | None = None
    category_id: uuid.UUID | None = None


class WorkflowPreviewCommand(BaseModel):
    """Dry-run a draft against one employee from the HR directory."""

    stages: list[WorkflowStageCreate] = Field(min_length=1, max_length=40)
    flow: list[FlowNode] = Field(default_factory=list, max_length=40)
    employee_id: str = Field(min_length=1, max_length=64)
    idea: PreviewIdea = Field(default_factory=PreviewIdea)

    @field_validator("stages")
    @classmethod
    def unique_stage_keys(cls, stages: list[WorkflowStageCreate]) -> list[WorkflowStageCreate]:
        return _normalise_stages(stages)

    @model_validator(mode="after")
    def flow_places_every_step(self) -> "WorkflowPreviewCommand":
        _check_flow(self.stages, self.flow)
        return self


class PreviewApprover(BaseModel):
    display_name: str
    email: str | None


class PreviewStep(BaseModel):
    key: str
    name: str
    level: int = 1
    # not_on_route: the sample idea's conditions send it down another branch.
    outcome: Literal["assigned", "skipped", "not_on_route"]
    mode: str
    approvers: list[PreviewApprover]
    note: str


class WorkflowPreviewResult(BaseModel):
    employee_name: str
    employee_email: str | None
    steps: list[PreviewStep]
