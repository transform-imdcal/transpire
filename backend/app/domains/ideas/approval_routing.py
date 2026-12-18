"""Approval routing: who approves each workflow step, and how steps advance.

Workflow steps are resolved *when they become active*, not at submission, so routing always
uses the latest HR directory and approver groups. Placeholder rows are still written at
submission so the idea's journey can be shown in advance; they are re-resolved on activation.

One ``IdeaApprovalStage`` row is one approver's task. Rows sharing ``stage_order`` form one
step. Steps marked ``parallel_with_previous`` share a *level* with the step before them: a
level opens all its steps at once and the route moves on when every one of them is done.
``completion`` is ``any`` (first approval closes the step) or ``all``; ``sequence``
orders approvers in an "all in sequence" step and is 0 everywhere else.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domains.configuration.models import ApproverGroup, WorkflowVersion
from app.domains.directory.models import DirectoryEmployee
from app.domains.ideas.models import Idea, IdeaApprovalStage
from app.domains.ideas.route_flow import idea_facts, route_for, route_stages
from app.domains.identity.access import ADMIN_ROLE_KEYS
from app.domains.identity.models import Membership, MembershipStatus, Role, User, membership_roles
from app.domains.identity.queries import contributing_membership

ROUTABLE_STATUSES = (MembershipStatus.ACTIVE, MembershipStatus.INVITED)
OPEN_STATUSES = ("pending", "waiting")

RELATIONSHIP_LABELS = {
    "reporting_manager": "Reporting manager",
    "hod": "Functional head",
    "department_head": "Department head",
}
MODE_LABELS = {
    "any": "Any one approves",
    "round_robin": "Round robin",
    "all_sequential": "All, in sequence",
    "all_parallel": "All, in parallel",
}


def stage_levels(stages: list[dict[str, object]]) -> list[int]:
    """The 1-based level of each step, in order. Parallel steps share their level."""
    levels: list[int] = []
    for index, stage in enumerate(stages):
        parallel = index > 0 and bool(stage.get("parallel_with_previous"))
        levels.append(levels[-1] if parallel else (levels[-1] + 1 if levels else 1))
    return levels


class LevelTracker:
    """Who approved the most recent level that had approvers, for "skip if same approver".

    Steps in one level are compared with the level before, never with each other."""

    def __init__(self) -> None:
        self.previous: set[uuid.UUID] = set()
        self._level: int | None = None
        self._current: set[uuid.UUID] = set()

    def enter(self, level: int) -> set[uuid.UUID]:
        if level != self._level:
            if self._current:
                self.previous = self._current
            self._current, self._level = set(), level
        return self.previous

    def record(self, resolved: "ResolvedStep") -> None:
        self._current |= {approver.user_id for approver in resolved.approvers}


@dataclass(frozen=True)
class Approver:
    membership_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    email: str


@dataclass
class ResolvedStep:
    approvers: list[Approver] = field(default_factory=list)
    completion: str = "all"
    sequential: bool = False
    note: str = ""

    @property
    def skipped(self) -> bool:
        return not self.approvers


async def _routable_approvers(
    session: AsyncSession, tenant_id: uuid.UUID, membership_ids: list[uuid.UUID]
) -> list[Approver]:
    """Members who can approve (active or invited, not Viewers), in the given order."""
    if not membership_ids:
        return []
    rows = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.id.in_(membership_ids),
                Membership.status.in_(ROUTABLE_STATUSES),
                contributing_membership(Membership.id, tenant_id),
            )
        )
    ).all()
    found = {
        membership.id: Approver(membership.id, user.id, user.display_name, user.email)
        for membership, user in rows
    }
    return [found[member_id] for member_id in membership_ids if member_id in found]


async def _membership_for_user(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> uuid.UUID | None:
    return await session.scalar(
        select(Membership.id).where(
            Membership.tenant_id == tenant_id, Membership.user_id == user_id
        )
    )


async def directory_record_for_user(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID
) -> DirectoryEmployee | None:
    user = await session.get(User, user_id)
    if user is None:
        return None
    return await session.scalar(
        select(DirectoryEmployee)
        .where(
            DirectoryEmployee.tenant_id == tenant_id,
            DirectoryEmployee.status != "left",
            (DirectoryEmployee.user_id == user_id)
            | (DirectoryEmployee.email == user.email.casefold()),
        )
        .order_by((DirectoryEmployee.user_id == user_id).desc())
        .limit(1)
    )


async def is_submitters_hod(session: AsyncSession, idea: Idea, user_id: uuid.UUID) -> bool:
    """Whether ``user_id`` is the head of department of the idea's submitter (HR file)."""
    subject = await directory_record_for_user(session, idea.tenant_id, idea.submitter_user_id)
    if subject is None or not subject.hod_employee_id:
        return False
    hod_user = await session.scalar(
        select(DirectoryEmployee.user_id).where(
            DirectoryEmployee.tenant_id == idea.tenant_id,
            DirectoryEmployee.employee_id == subject.hod_employee_id,
            DirectoryEmployee.status != "left",
        )
    )
    return hod_user is not None and hod_user == user_id


def can_review_edit(
    idea: Idea, stages: list[IdeaApprovalStage], user_id: uuid.UUID, hod: bool
) -> bool:
    """Approvers on the idea's route, and the submitter's HoD, may edit it in approval."""
    if idea.status.value != "submitted" or idea.submitter_user_id == user_id:
        return False
    return hod or any(
        stage.assignee_user_id == user_id and stage.status != "reassigned" for stage in stages
    )


async def _resolve_dynamic(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    relationship: str,
    subject: DirectoryEmployee | None,
) -> tuple[list[Approver], str]:
    label = RELATIONSHIP_LABELS.get(relationship, relationship)
    if subject is None:
        return [], f"{label}: the submitter is not in the HR directory."
    target_id = (
        subject.manager_employee_id
        if relationship == "reporting_manager"
        else subject.hod_employee_id
    )
    if not target_id:
        return [], f"{label}: none recorded for {subject.display_name} in their HR source."
    target = await session.scalar(
        select(DirectoryEmployee).where(
            DirectoryEmployee.tenant_id == tenant_id, DirectoryEmployee.employee_id == target_id
        )
    )
    if target is None:
        return [], f"{label}: HR ID {target_id} is not in any HR source."
    if target.status == "left":
        return [], f"{label}: {target.display_name} has left the organisation."
    if target.user_id is None:
        return [], f"{label}: {target.display_name} has no TRANSPIRE account yet."
    membership_id = await _membership_for_user(session, tenant_id, target.user_id)
    approvers = await _routable_approvers(
        session, tenant_id, [membership_id] if membership_id else []
    )
    if not approvers:
        return [], f"{label}: {target.display_name} cannot approve in this workspace."
    return approvers, f"{label} of {subject.display_name}, from the HR directory."


async def _resolve_department_head(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    stage: dict[str, object],
    submitter_user_id: uuid.UUID,
    subject: DirectoryEmployee | None,
) -> tuple[list[Approver], str]:
    """The head kept for the submitter's (or a named) department, by the most specific rule
    covering the submitter's site: site, then country, then group."""
    from app.domains.configuration.department_heads import find_department_head
    from app.domains.configuration.org import load_org_catalog, match_org

    membership = await session.scalar(
        select(Membership).where(
            Membership.tenant_id == tenant_id, Membership.user_id == submitter_user_id
        )
    )
    site_id = membership.site_id if membership else None
    department_id = membership.department_id if membership else None
    if (site_id is None or department_id is None) and subject is not None:
        # No account yet (the builder's test) or no profile: place them from the HR file.
        hr_site, hr_department = match_org(
            await load_org_catalog(session, tenant_id),
            subject.location,
            subject.effective_department,
        )
        site_id = site_id or hr_site
        department_id = department_id or hr_department
    named = stage.get("department_id")
    if named:
        department_id = uuid.UUID(str(named))
    found = await find_department_head(session, tenant_id, department_id, site_id)
    if found.membership_id is None:
        return [], found.note
    approvers = await _routable_approvers(session, tenant_id, [found.membership_id])
    if not approvers:
        return [], f"{found.note} The head cannot approve in this workspace."
    return approvers, f"{found.note} {approvers[0].name}."


async def _group_members(
    session: AsyncSession, tenant_id: uuid.UUID, group_id: str | None, *, lock: bool
) -> tuple[ApproverGroup | None, list[Approver]]:
    if not group_id:
        return None, []
    statement = select(ApproverGroup).where(
        ApproverGroup.tenant_id == tenant_id, ApproverGroup.id == uuid.UUID(str(group_id))
    )
    group = await session.scalar(statement.with_for_update() if lock else statement)
    if group is None or not group.is_active:
        return group, []
    member_ids = [uuid.UUID(str(value)) for value in group.member_membership_ids]
    return group, await _routable_approvers(session, tenant_id, member_ids)


async def _workspace_admin(
    session: AsyncSession, tenant_id: uuid.UUID, exclude_user_id: uuid.UUID
) -> list[Approver]:
    row = (
        await session.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .join(membership_roles, membership_roles.c.membership_id == Membership.id)
            .join(Role, Role.id == membership_roles.c.role_id)
            .where(
                Membership.tenant_id == tenant_id,
                Membership.status == MembershipStatus.ACTIVE,
                Role.tenant_id == tenant_id,
                Role.key.in_(ADMIN_ROLE_KEYS),
                User.id != exclude_user_id,
            )
            .order_by(User.display_name)
            .limit(1)
        )
    ).first()
    return [Approver(row[0].id, row[1].id, row[1].display_name, row[1].email)] if row else []


async def resolve_step(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    stage: dict[str, object],
    submitter_user_id: uuid.UUID,
    previous_approver_ids: set[uuid.UUID],
    *,
    activate: bool,
    subject: DirectoryEmployee | None = None,
    subject_loaded: bool = False,
) -> ResolvedStep:
    """Work out who approves one step for one submitter.

    ``activate`` advances round-robin rotation; placeholders and previews leave it alone.
    """
    source = str(
        stage.get("source") or ("person" if stage.get("assignee_membership_id") else "group")
    )
    mode = str(stage.get("mode") or "any")
    notes: list[str] = []
    approvers: list[Approver] = []
    completion, sequential = "all", False

    if source == "dynamic" and stage.get("relationship") == "department_head":
        if not subject_loaded:
            subject = await directory_record_for_user(session, tenant_id, submitter_user_id)
        approvers, note = await _resolve_department_head(
            session, tenant_id, stage, submitter_user_id, subject
        )
        notes.append(note)
    elif source == "dynamic":
        if not subject_loaded:
            subject = await directory_record_for_user(session, tenant_id, submitter_user_id)
        approvers, note = await _resolve_dynamic(
            session, tenant_id, str(stage.get("relationship")), subject
        )
        notes.append(note)
    elif source == "person":
        member_id = stage.get("assignee_membership_id")
        approvers = await _routable_approvers(
            session, tenant_id, [uuid.UUID(str(member_id))] if member_id else []
        )
        if not approvers:
            notes.append("The assigned person can no longer approve.")
    else:
        group, members = await _group_members(
            session, tenant_id, stage.get("group_id"), lock=activate and mode == "round_robin"
        )
        members = [member for member in members if member.user_id != submitter_user_id]
        group_name = group.name if group else "The approver group"
        if not members:
            notes.append(f"{group_name} has no one available to approve.")
        elif mode == "round_robin":
            approvers = [members[(group.round_robin_cursor if group else 0) % len(members)]]
            if activate and group is not None:
                group.round_robin_cursor += 1
            notes.append(f"{group_name}, round robin.")
        else:
            approvers = members
            completion = "any" if mode == "any" else "all"
            sequential = mode == "all_sequential"
            notes.append(f"{group_name}, {MODE_LABELS.get(mode, mode).lower()}.")

    if any(approver.user_id == submitter_user_id for approver in approvers):
        approvers = [approver for approver in approvers if approver.user_id != submitter_user_id]
        notes.append("The submitter cannot approve their own idea.")

    if not approvers:
        # A reporting manager or HoD who cannot be found, or who is the submitter, means
        # the step is skipped; the reason stays on the idea. Fallbacks apply to fixed steps.
        rule = "skip" if source == "dynamic" else str(stage.get("on_unresolved") or "skip")
        if rule == "fallback_group":
            group, members = await _group_members(
                session, tenant_id, stage.get("fallback_group_id"), lock=False
            )
            approvers = [member for member in members if member.user_id != submitter_user_id]
            completion, sequential = "any", False
            if approvers and group is not None:
                notes.append(f"Sent to fallback group {group.name}.")
        elif rule == "fallback_admin":
            approvers = await _workspace_admin(session, tenant_id, submitter_user_id)
            completion, sequential = "any", False
            if approvers:
                notes.append("Sent to a Workspace Admin.")
        if not approvers:
            notes.append("Step skipped: no approver available.")
            return ResolvedStep(note=" ".join(notes))

    if (
        stage.get("skip_if_same_as_previous", True)
        and previous_approver_ids
        and {approver.user_id for approver in approvers} <= previous_approver_ids
    ):
        return ResolvedStep(note="Step skipped: same approver as the previous step.")

    return ResolvedStep(
        approvers=approvers, completion=completion, sequential=sequential, note=" ".join(notes)
    )


def _rows_for(
    idea: Idea,
    stage: dict[str, object],
    order: int,
    round_number: int,
    resolved: ResolvedStep,
    *,
    status: str,
) -> list[IdeaApprovalStage]:
    common = {
        "tenant_id": idea.tenant_id,
        "idea_id": idea.id,
        "round_number": round_number,
        "stage_order": order,
        "stage_key": str(stage.get("key", f"stage_{order}")),
        "stage_name": str(stage.get("name", f"Approval stage {order}")),
        "sla_hours": int(stage.get("sla_hours", 48)),
        "resolution_note": resolved.note or None,
    }
    if resolved.skipped:
        return [IdeaApprovalStage(**common, status="skipped", completion="all", sequence=0)]
    return [
        IdeaApprovalStage(
            **common,
            assignee_membership_id=approver.membership_id,
            assignee_user_id=approver.user_id,
            assignee_name=approver.name,
            assignee_email=approver.email,
            completion=resolved.completion,
            sequence=position + 1 if resolved.sequential else 0,
            status=status,
        )
        for position, approver in enumerate(resolved.approvers)
    ]


async def instantiate_round(
    session: AsyncSession,
    idea: Idea,
    version: WorkflowVersion,
    round_number: int,
    now: datetime,
) -> bool:
    """Write the journey for a new approval round and activate its first step.

    Returns False when every step was skipped (nothing to approve).
    """
    # The workflow's conditions pick this idea's steps once, at (re)submission.
    route = route_for(list(version.stages), list(version.flow or []), idea_facts(idea))
    idea.approval_route = route
    subject = await directory_record_for_user(session, idea.tenant_id, idea.submitter_user_id)
    levels = stage_levels(route)
    tracker = LevelTracker()
    for index, stage in enumerate(route):
        resolved = await resolve_step(
            session,
            idea.tenant_id,
            stage,
            idea.submitter_user_id,
            tracker.enter(levels[index]),
            activate=False,
            subject=subject,
            subject_loaded=True,
        )
        session.add_all(_rows_for(idea, stage, index + 1, round_number, resolved, status="waiting"))
        tracker.record(resolved)
    await session.flush()
    return await activate_next_step(session, idea, version, round_number, after_order=0, now=now)


async def _approved_user_ids(
    session: AsyncSession, idea: Idea, round_number: int, order: int, levels: list[int]
) -> set[uuid.UUID]:
    """Everyone who approved in the latest earlier level that had approvals."""
    level = levels[order - 1] if 0 < order <= len(levels) else order
    before_order = (levels.index(level) + 1) if level in levels else order
    rows = (
        await session.execute(
            select(IdeaApprovalStage.stage_order, IdeaApprovalStage.assignee_user_id).where(
                IdeaApprovalStage.tenant_id == idea.tenant_id,
                IdeaApprovalStage.idea_id == idea.id,
                IdeaApprovalStage.round_number == round_number,
                IdeaApprovalStage.stage_order < before_order,
                IdeaApprovalStage.status == "approve",
            )
        )
    ).all()
    if not rows:
        return set()

    def level_of(stage_order: int) -> int:
        return levels[stage_order - 1] if 0 < stage_order <= len(levels) else stage_order

    last = max(level_of(stage_order) for stage_order, _ in rows)
    return {user_id for stage_order, user_id in rows if level_of(stage_order) == last and user_id}


def _open_first(rows: list[IdeaApprovalStage], now: datetime) -> None:
    first_sequence = min(row.sequence for row in rows)
    for row in rows:
        if row.sequence == first_sequence:
            row.status = "pending"
            row.due_at = now + timedelta(hours=row.sla_hours)


async def activate_next_step(
    session: AsyncSession,
    idea: Idea,
    version: WorkflowVersion,
    round_number: int,
    *,
    after_order: int,
    now: datetime,
) -> bool:
    """Open the next level after step ``after_order`` finished. False when none is left.

    When ``after_order`` shares its level with steps that are still open, nothing new opens
    and the result is True: the route waits for the rest of the level.
    """
    stages = route_stages(idea, version)
    levels = stage_levels(stages)
    start = 0
    if 0 < after_order <= len(stages):
        level = levels[after_order - 1]
        siblings = [
            index + 1
            for index, value in enumerate(levels)
            if value == level and index + 1 != after_order
        ]
        if siblings and await session.scalar(
            select(func.count())
            .select_from(IdeaApprovalStage)
            .where(
                IdeaApprovalStage.tenant_id == idea.tenant_id,
                IdeaApprovalStage.idea_id == idea.id,
                IdeaApprovalStage.round_number == round_number,
                IdeaApprovalStage.stage_order.in_(siblings),
                IdeaApprovalStage.status.in_(OPEN_STATUSES),
            )
        ):
            return True
        start = max(index for index, value in enumerate(levels) if value == level) + 1
    elif after_order > len(stages):
        start = len(stages)
    subject = await directory_record_for_user(session, idea.tenant_id, idea.submitter_user_id)
    index = start
    while index < len(stages):
        level_indexes = [i for i in range(index, len(stages)) if levels[i] == levels[index]]
        opened = False
        for i in level_indexes:
            stage, order = stages[i], i + 1
            await session.execute(
                delete(IdeaApprovalStage).where(
                    IdeaApprovalStage.tenant_id == idea.tenant_id,
                    IdeaApprovalStage.idea_id == idea.id,
                    IdeaApprovalStage.round_number == round_number,
                    IdeaApprovalStage.stage_order == order,
                    IdeaApprovalStage.status.in_(("waiting", "skipped")),
                )
            )
            resolved = await resolve_step(
                session,
                idea.tenant_id,
                stage,
                idea.submitter_user_id,
                await _approved_user_ids(session, idea, round_number, order, levels),
                activate=True,
                subject=subject,
                subject_loaded=True,
            )
            rows = _rows_for(idea, stage, order, round_number, resolved, status="waiting")
            if not resolved.skipped:
                _open_first(rows, now)
                opened = True
            session.add_all(rows)
        await session.flush()
        if opened:
            return True
        index = level_indexes[-1] + 1
    return False


async def complete_task(session: AsyncSession, task: IdeaApprovalStage, now: datetime) -> bool:
    """Record an approval on one task. True when its whole step is now complete.

    In an "any one" step the first approval closes the other "any one" tasks. A task with
    ``completion == "all"`` must still approve on its own: that covers everyone in an "all"
    step and an extra approver brought into any step.
    """
    siblings = list(
        (
            await session.scalars(
                select(IdeaApprovalStage)
                .where(
                    IdeaApprovalStage.tenant_id == task.tenant_id,
                    IdeaApprovalStage.idea_id == task.idea_id,
                    IdeaApprovalStage.round_number == task.round_number,
                    IdeaApprovalStage.stage_order == task.stage_order,
                    IdeaApprovalStage.id != task.id,
                    IdeaApprovalStage.status.in_(OPEN_STATUSES),
                )
                .order_by(IdeaApprovalStage.sequence)
                .with_for_update()
            )
        ).all()
    )
    if task.completion == "any":
        for sibling in [item for item in siblings if item.completion == "any"]:
            sibling.status = "superseded"
            sibling.resolution_note = f"Closed: {task.assignee_name} approved for the group."
            siblings.remove(sibling)
    elif not any(item.completion == "all" for item in siblings) and any(
        item.completion == "any" for item in siblings
    ):
        # An extra approver approved; the step still needs one of its "any one" approvers.
        return False
    waiting = [sibling for sibling in siblings if sibling.status == "waiting"]
    if any(sibling.status == "pending" for sibling in siblings):
        return False
    if waiting:
        next_sequence = min(sibling.sequence for sibling in waiting)
        for sibling in waiting:
            if sibling.sequence == next_sequence:
                sibling.status = "pending"
                sibling.due_at = now + timedelta(hours=sibling.sla_hours)
        return False
    return True


async def close_round(session: AsyncSession, task: IdeaApprovalStage) -> None:
    """A rejection or correction request ends the round: cancel every open task."""
    for open_task in (
        await session.scalars(
            select(IdeaApprovalStage).where(
                IdeaApprovalStage.tenant_id == task.tenant_id,
                IdeaApprovalStage.idea_id == task.idea_id,
                IdeaApprovalStage.round_number == task.round_number,
                IdeaApprovalStage.id != task.id,
                IdeaApprovalStage.status.in_(OPEN_STATUSES),
            )
        )
    ).all():
        open_task.status = "cancelled"


@dataclass
class RerouteResult:
    notes: list[str] = field(default_factory=list)
    # The active step resolved to nobody and was skipped: the caller must open the next
    # step, or complete the approval when none is left.
    step_skipped_at: int | None = None


async def reroute_pending(
    session: AsyncSession, idea: Idea, version: WorkflowVersion, now: datetime
) -> RerouteResult:
    """Re-resolve the active steps of one idea after HR or group changes.

    Pending tasks whose approver should change are closed as "reassigned" and the new
    approvers get fresh pending tasks. Decisions already made are never touched. Returns
    human-readable notes for the run report; no notes when nothing changed. With parallel
    steps, every open step of the active level is checked.
    """
    pending = list(
        (
            await session.scalars(
                select(IdeaApprovalStage)
                .where(
                    IdeaApprovalStage.tenant_id == idea.tenant_id,
                    IdeaApprovalStage.idea_id == idea.id,
                    IdeaApprovalStage.status == "pending",
                    # Delegated, added, returned and reopened tasks were chosen by a person,
                    # not by the route: HR changes leave them alone.
                    IdeaApprovalStage.origin == "route",
                )
                .order_by(IdeaApprovalStage.stage_order)
                .with_for_update()
            )
        ).all()
    )
    result = RerouteResult()
    by_order: dict[tuple[int, int], list[IdeaApprovalStage]] = {}
    for task in pending:
        by_order.setdefault((task.round_number, task.stage_order), []).append(task)
    stages = route_stages(idea, version)
    levels = stage_levels(stages)
    for (round_number, order), tasks in by_order.items():
        if order > len(stages):
            continue
        step = await _reroute_step(session, idea, stages, levels, round_number, order, tasks, now)
        result.notes.extend(step.notes)
        if step.step_skipped_at is not None:
            result.step_skipped_at = step.step_skipped_at
    return result


async def _reroute_step(
    session: AsyncSession,
    idea: Idea,
    stages: list[dict[str, object]],
    levels: list[int],
    round_number: int,
    order: int,
    pending: list[IdeaApprovalStage],
    now: datetime,
) -> RerouteResult:
    stage = stages[order - 1]
    if any(
        # A delegated step keeps its delegate: HR changes move it only if they cannot approve.
        task.status in ("approve", "delegated") or task.origin != "route"
        for task in (
            await session.scalars(
                select(IdeaApprovalStage).where(
                    IdeaApprovalStage.tenant_id == idea.tenant_id,
                    IdeaApprovalStage.idea_id == idea.id,
                    IdeaApprovalStage.round_number == round_number,
                    IdeaApprovalStage.stage_order == order,
                )
            )
        ).all()
    ):
        # Part of this step is already decided; re-routing the rest would mix approver sets.
        current_ids = {task.assignee_membership_id for task in pending}
        still_routable = {
            approver.membership_id
            for approver in await _routable_approvers(
                session, idea.tenant_id, [member for member in current_ids if member]
            )
        }
        if current_ids <= still_routable:
            return RerouteResult()
    current = {task.assignee_user_id for task in pending}
    available = await _routable_approvers(
        session,
        idea.tenant_id,
        [task.assignee_membership_id for task in pending if task.assignee_membership_id],
    )
    source = str(stage.get("source") or "group")
    if source != "dynamic" and len(available) == len(pending):
        return RerouteResult()  # Group and person steps move only when someone cannot approve.
    resolved = await resolve_step(
        session,
        idea.tenant_id,
        stage,
        idea.submitter_user_id,
        await _approved_user_ids(session, idea, round_number, order, levels),
        activate=True,
    )
    if not resolved.skipped and {approver.user_id for approver in resolved.approvers} == current:
        return RerouteResult()
    for task in pending:
        task.status = "reassigned"
        task.resolution_note = f"Reassigned {now:%d %b %Y}: {resolved.note}"
    await session.execute(
        delete(IdeaApprovalStage).where(
            IdeaApprovalStage.tenant_id == idea.tenant_id,
            IdeaApprovalStage.idea_id == idea.id,
            IdeaApprovalStage.round_number == round_number,
            IdeaApprovalStage.stage_order == order,
            IdeaApprovalStage.status == "waiting",
        )
    )
    if resolved.skipped:
        session.add_all(_rows_for(idea, stage, order, round_number, resolved, status="skipped"))
        await session.flush()
        return RerouteResult(
            notes=[f"{idea.reference}: {stage.get('name')} skipped. {resolved.note}"],
            step_skipped_at=order,
        )
    rows = _rows_for(idea, stage, order, round_number, resolved, status="waiting")
    _open_first(rows, now)
    session.add_all(rows)
    await session.flush()
    names = ", ".join(approver.name for approver in resolved.approvers)
    return RerouteResult(notes=[f"{idea.reference}: {stage.get('name')} reassigned to {names}."])


# Stored decisions use the verb ("approve", "reject"), as the approval API always has.
_STEP_STATUS_PRIORITY = (
    "reject",
    "pending",
    "waiting",
    "needs_correction",
    "approve",
    "skipped",
    "cancelled",
)


def step_status(tasks: list[IdeaApprovalStage]) -> str:
    """One status for a step made of several approver tasks."""
    statuses = {
        task.status
        for task in tasks
        if task.status not in ("reassigned", "superseded", "delegated", "reversed")
    }
    if not statuses:
        return "approve"
    for status in _STEP_STATUS_PRIORITY:
        if status in statuses:
            if status in ("pending", "waiting") and "approve" in statuses:
                return "pending"
            return status
    return next(iter(statuses))


def collapse_steps(tasks: list[IdeaApprovalStage]) -> list[tuple[IdeaApprovalStage, str]]:
    """First task of each (round, step) with the step's combined status, in order."""
    grouped: dict[tuple[int, int], list[IdeaApprovalStage]] = {}
    for task in tasks:
        grouped.setdefault((task.round_number, task.stage_order), []).append(task)
    return [(group[0], step_status(group)) for _, group in sorted(grouped.items())]


def approver_label(stage: dict[str, object], group_names: dict[str, str]) -> str | None:
    """Who a step goes to, in words a submitter understands, before it is resolved."""
    source = stage.get("source")
    if source == "dynamic":
        return (
            "Your reporting manager"
            if stage.get("relationship") == "reporting_manager"
            else "Your head of department"
        )
    if source == "group":
        name = group_names.get(str(stage.get("group_id")), "Approver group")
        return f"{name} (approver group)"
    value = stage.get("assignee_name")
    return str(value) if value else None


def _level_of(levels: list[int], stage_order: int) -> int:
    return levels[stage_order - 1] if 0 < stage_order <= len(levels) else stage_order


async def transaction_time(session: AsyncSession) -> datetime:
    """The database's transaction timestamp, the same value ``created_at`` gets."""
    return await session.scalar(select(func.now()))  # type: ignore[return-value]


async def _round_tasks(
    session: AsyncSession, idea: Idea, round_number: int, *, lock: bool = False
) -> list[IdeaApprovalStage]:
    statement = (
        select(IdeaApprovalStage)
        .where(
            IdeaApprovalStage.tenant_id == idea.tenant_id,
            IdeaApprovalStage.idea_id == idea.id,
            IdeaApprovalStage.round_number == round_number,
        )
        .order_by(IdeaApprovalStage.stage_order, IdeaApprovalStage.created_at)
    )
    return list((await session.scalars(statement.with_for_update() if lock else statement)).all())


def _copy_task(
    task: IdeaApprovalStage,
    *,
    origin: str,
    note: str,
    now: datetime,
    completion: str | None = None,
    assignee: Approver | None = None,
) -> IdeaApprovalStage:
    """A new pending task in the same step as ``task`` (for its approver, or ``assignee``)."""
    return IdeaApprovalStage(
        tenant_id=task.tenant_id,
        idea_id=task.idea_id,
        round_number=task.round_number,
        stage_order=task.stage_order,
        stage_key=task.stage_key,
        stage_name=task.stage_name,
        sla_hours=task.sla_hours,
        completion=completion or task.completion,
        sequence=0 if assignee else task.sequence,
        assignee_membership_id=assignee.membership_id if assignee else task.assignee_membership_id,
        assignee_user_id=assignee.user_id if assignee else task.assignee_user_id,
        assignee_name=assignee.name if assignee else task.assignee_name,
        assignee_email=assignee.email if assignee else task.assignee_email,
        status="pending",
        origin=origin,
        due_at=now + timedelta(hours=task.sla_hours),
        resolution_note=note,
    )


async def return_to_previous_level(
    session: AsyncSession,
    idea: Idea,
    version: WorkflowVersion | None,
    task: IdeaApprovalStage,
    now: datetime,
) -> list[IdeaApprovalStage]:
    """Send a correction request down one level instead of to the submitter.

    The approvers who approved the nearest earlier level (in this round) each get a new
    task in their step: they can edit the idea and approve it again, which re-opens the
    requesting level. Returns the new tasks; empty when there is no earlier approval, in
    which case the caller hands the idea back to the submitter.
    """
    levels = stage_levels(route_stages(idea, version))
    current = _level_of(levels, task.stage_order)
    tasks = await _round_tasks(session, idea, task.round_number, lock=True)
    approvals = [
        row
        for row in tasks
        if row.status == "approve"
        and row.assignee_user_id
        and _level_of(levels, row.stage_order) < current
    ]
    if not approvals:
        return []
    target = max(_level_of(levels, row.stage_order) for row in approvals)
    latest: dict[tuple[int, uuid.UUID], IdeaApprovalStage] = {}
    for row in approvals:
        if _level_of(levels, row.stage_order) == target:
            latest[(row.stage_order, row.assignee_user_id)] = row  # type: ignore[index]
    # Close the requesting level's other open work; later placeholders stay for re-routing.
    for row in tasks:
        if row.id != task.id and row.status in OPEN_STATUSES:
            level = _level_of(levels, row.stage_order)
            if level == current or row.status == "pending":
                row.status = "cancelled"
                row.resolution_note = f"Closed: {task.assignee_name} asked for a correction."
    who = task.assignee_name or "The approver"
    reason = (task.decision_comment or "").strip()
    returned = [
        _copy_task(
            row,
            origin="returned",
            completion="any",
            note=f"Returned by {who} for correction: {reason}",
            now=now,
        )
        for row in latest.values()
    ]
    session.add_all(returned)
    await session.flush()
    return returned


def _reorder_step(open_rows: list[IdeaApprovalStage], now: datetime) -> None:
    """After a reversal, open the step's tasks in its own order: in an "all, in sequence"
    step only the earliest unapproved approver is asked; everyone else (parallel, "any one"
    and added approvers, who carry sequence 0) is asked at once."""
    sequenced = [row for row in open_rows if row.sequence]
    first = min((row.sequence for row in sequenced), default=0)
    for row in open_rows:
        if row.sequence and row.sequence != first:
            row.status = "waiting"
            row.due_at = None
        elif row.status != "pending":
            row.status = "pending"
            row.due_at = now + timedelta(hours=row.sla_hours)


# Decisions a Workspace Admin can reverse.
REVERSIBLE_DECISIONS = ("approve", "reject", "needs_correction")


async def reverse_decision(
    session: AsyncSession,
    idea: Idea,
    version: WorkflowVersion | None,
    task: IdeaApprovalStage,
    admin_name: str,
    reason: str,
    now: datetime,
) -> IdeaApprovalStage:
    """Undo one decision of the current round and give the step back to the same approver.

    Everything that followed from the decision is undone too: decisions at later levels and
    any task created after it (returned, reopened or re-routed work) are marked "reversed",
    open ones are cancelled, and placeholders for later levels are written again. Parallel
    steps of the same level that were decided independently keep their decisions.
    """
    stages = route_stages(idea, version)
    levels = stage_levels(stages)
    level = _level_of(levels, task.stage_order)
    decided_at = task.actioned_at or now
    note = f"Reversed by {admin_name}: {reason}"
    restored: list[IdeaApprovalStage] = []
    for row in await _round_tasks(session, idea, task.round_number, lock=True):
        if row.id == task.id:
            continue
        row_level = _level_of(levels, row.stage_order)
        # Only work at later levels follows from the decision, plus the tasks a correction
        # request sent back to an earlier level (created with it: decisions store the
        # transaction time). Work at the same level created afterwards (another step's
        # delegation or added approver) is independent and keeps its state.
        later = row_level > level or (
            row_level < level and row.created_at is not None and row.created_at >= decided_at
        )
        if not later:
            # Open work this decision closed: a rejection or correction cancels the rest of
            # the round, an "any one" approval supersedes the step's other approvers. Older
            # closed rows (earlier correction cycles) are history and stay as they are.
            closed_by_decision = (
                row_level == level
                and row.actioned_at is None
                and row.status in ("cancelled", "superseded")
                and row.updated_at is not None
                and row.updated_at >= decided_at
            )
            if not closed_by_decision:
                continue
            if row.stage_order == task.stage_order and row.assignee_user_id:
                # Same step: give it back, so an "all" step still needs every approver.
                row.status = "waiting"
                row.resolution_note = None
                row.due_at = None
                restored.append(row)
            elif row.status == "cancelled":
                # Another step of the level: re-resolved below.
                await session.delete(row)
            continue
        if row.status in ("waiting", "skipped") or (
            row.status == "cancelled" and row.actioned_at is None
        ):
            await session.delete(row)
        elif row.status in OPEN_STATUSES:
            row.status = "cancelled"
            row.resolution_note = f"Closed: an earlier decision was reversed. {note}"
        elif row.status in (*REVERSIBLE_DECISIONS, "delegated", "superseded"):
            row.status = "reversed"
            row.resolution_note = f"An earlier decision was reversed. {note}"
    task.status = "reversed"
    task.resolution_note = note
    reopened = _copy_task(task, origin="reopened", note=note, now=now)
    session.add(reopened)
    await session.flush()
    _reorder_step(
        [
            row
            for row in await _round_tasks(session, idea, task.round_number)
            if row.stage_order == task.stage_order and row.status in OPEN_STATUSES
        ],
        now,
    )
    await session.flush()

    # Other steps of the same level with nothing open and no approval start again.
    rows = await _round_tasks(session, idea, task.round_number)
    subject = await directory_record_for_user(session, idea.tenant_id, idea.submitter_user_id)
    for index, stage in enumerate(stages):
        order = index + 1
        if levels[index] != level or order == task.stage_order:
            continue
        step_rows = [row for row in rows if row.stage_order == order]
        if any(row.status in (*OPEN_STATUSES, "approve") for row in step_rows):
            continue
        for row in step_rows:
            if row.status in ("waiting", "skipped", "cancelled") and row.actioned_at is None:
                await session.delete(row)
        resolved = await resolve_step(
            session,
            idea.tenant_id,
            stage,
            idea.submitter_user_id,
            await _approved_user_ids(session, idea, task.round_number, order, levels),
            activate=True,
            subject=subject,
            subject_loaded=True,
        )
        new_rows = _rows_for(idea, stage, order, task.round_number, resolved, status="waiting")
        if not resolved.skipped:
            _open_first(new_rows, now)
        session.add_all(new_rows)
    # Placeholders for the levels after, so the journey shows what is still to come.
    tracker = LevelTracker()
    for index, stage in enumerate(stages):
        if levels[index] <= level:
            continue
        resolved = await resolve_step(
            session,
            idea.tenant_id,
            stage,
            idea.submitter_user_id,
            tracker.enter(levels[index]),
            activate=False,
            subject=subject,
            subject_loaded=True,
        )
        session.add_all(
            _rows_for(idea, stage, index + 1, task.round_number, resolved, status="waiting")
        )
        tracker.record(resolved)
    await session.flush()
    return reopened
