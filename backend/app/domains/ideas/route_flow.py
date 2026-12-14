"""Condition blocks in an approval workflow, Power Automate style.

A workflow version keeps every step in ``stages`` (a flat list, so validation, group usage
and history keep working) and, optionally, a ``flow``: the order those steps run in, with
condition blocks that send an idea down a *Yes* or a *No* branch::

    [
        {"type": "step", "key": "rm"},
        {
            "type": "condition",
            "key": "is_project",
            "name": "Is it a project?",
            "match": "all",                      # all rules, or any one rule
            "rules": [{"field": "idea_type", "operator": "is_any_of", "values": ["project"]}],
            "yes": [{"type": "step", "key": "finance"}],
            "no": [],
        },
        {"type": "step", "key": "oe_head"},      # after the block, both branches continue here
    ]

An empty ``flow`` means "every step, in ``stages`` order", which is how every workflow
published before conditions existed behaves. When an idea is submitted the flow is walked
once with the idea's facts, and the resulting list of steps becomes that idea's route
(``Idea.approval_route``): later edits to the idea never move it to a different branch.
"""

from collections.abc import Iterable, Iterator, Mapping
from typing import Any

# The facts a condition can test, with the label the builder shows.
CONDITION_FIELDS: dict[str, str] = {
    "idea_type": "Idea type",
    "project_category": "Project category",
    "impacts": "SQDCP pillar",
    "site_id": "Site",
    "department_id": "Department",
    "category_id": "Category",
}
# Fields holding several values (an idea can touch more than one pillar).
MULTI_VALUE_FIELDS = frozenset({"impacts"})
OPERATORS = ("is_any_of", "is_none_of")
MAX_DEPTH = 4


def idea_facts(idea: Any) -> dict[str, set[str]]:
    """What a condition can see about one idea, as sets of lower-case strings."""
    facts: dict[str, set[str]] = {}
    for field in CONDITION_FIELDS:
        value = getattr(idea, field, None)
        if value is None or value == "":
            facts[field] = set()
        elif field in MULTI_VALUE_FIELDS:
            facts[field] = {str(item).casefold() for item in value or []}
        else:
            facts[field] = {str(value).casefold()}
    return facts


def rule_matches(rule: Mapping[str, Any], facts: Mapping[str, set[str]]) -> bool:
    wanted = {str(value).casefold() for value in rule.get("values") or []}
    present = facts.get(str(rule.get("field")), set())
    hit = bool(wanted & present)
    return not hit if rule.get("operator") == "is_none_of" else hit


def condition_matches(node: Mapping[str, Any], facts: Mapping[str, set[str]]) -> bool:
    rules = list(node.get("rules") or [])
    if not rules:
        return True
    results = (rule_matches(rule, facts) for rule in rules)
    return any(results) if node.get("match") == "any" else all(results)


def _walk(
    nodes: Iterable[Mapping[str, Any]], facts: Mapping[str, set[str]] | None
) -> Iterator[str]:
    for node in nodes:
        if node.get("type") == "condition":
            if facts is None:  # every branch, for "which steps are used anywhere"
                yield from _walk(node.get("yes") or [], None)
                yield from _walk(node.get("no") or [], None)
            else:
                branch = "yes" if condition_matches(node, facts) else "no"
                yield from _walk(node.get(branch) or [], facts)
        else:
            yield str(node.get("key"))


def flow_step_keys(flow: list[Mapping[str, Any]]) -> list[str]:
    """Every step key the flow places, in drawing order, across all branches."""
    return list(_walk(flow, None))


def route_for(
    stages: list[dict[str, Any]], flow: list[dict[str, Any]] | None, facts: Mapping[str, set[str]]
) -> list[dict[str, Any]]:
    """The steps one idea goes through, in order.

    The first step of the route never runs "in parallel with the previous" one: there is
    no previous step, which can happen when a branch's first step was drawn as parallel
    to a step the idea did not take.
    """
    if not flow:
        route = [dict(stage) for stage in stages]
    else:
        by_key = {str(stage.get("key")): stage for stage in stages}
        route = [dict(by_key[key]) for key in _walk(flow, facts) if key in by_key]
    if route:
        route[0]["parallel_with_previous"] = False
    return route


def route_stages(idea: Any, version: Any) -> list[dict[str, Any]]:
    """The route an idea follows: its own snapshot, else the version's steps (older ideas)."""
    route = getattr(idea, "approval_route", None)
    if route:
        return list(route)
    return list(version.stages) if version is not None else []


def validate_flow(flow: list[Mapping[str, Any]], step_keys: list[str]) -> list[str]:
    """Problems with a flow; an empty list when it is usable.

    Each step appears exactly once, every condition has at least one rule and a step in
    one of its branches, and nesting stays shallow enough to read.
    """
    problems: list[str] = []
    seen: list[str] = []

    def visit(nodes: list[Mapping[str, Any]], depth: int) -> None:
        for node in nodes:
            if node.get("type") == "condition":
                name = str(node.get("name") or "A condition")
                if depth >= MAX_DEPTH:
                    problems.append(f"{name}: conditions can be nested {MAX_DEPTH} deep at most.")
                    continue
                rules = list(node.get("rules") or [])
                if not rules:
                    problems.append(f"{name}: add at least one rule.")
                for rule in rules:
                    if rule.get("field") not in CONDITION_FIELDS:
                        problems.append(f"{name}: choose what the rule checks.")
                    elif rule.get("operator") not in OPERATORS:
                        problems.append(f"{name}: choose how the rule compares.")
                    elif not rule.get("values"):
                        problems.append(
                            f"{name}: pick at least one "
                            f"{CONDITION_FIELDS[str(rule['field'])].lower()}."
                        )
                if not (node.get("yes") or node.get("no")):
                    problems.append(f"{name}: add a step to the Yes or the No branch.")
                visit(list(node.get("yes") or []), depth + 1)
                visit(list(node.get("no") or []), depth + 1)
            else:
                seen.append(str(node.get("key")))

    visit(list(flow), 0)
    if sorted(seen) != sorted(step_keys):
        missing = sorted(set(step_keys) - set(seen))
        repeated = sorted({key for key in seen if seen.count(key) > 1})
        unknown = sorted(set(seen) - set(step_keys))
        if missing:
            problems.append(f"Place every step in the flow (missing: {', '.join(missing)}).")
        if repeated:
            problems.append(f"Each step can appear once (repeated: {', '.join(repeated)}).")
        if unknown:
            problems.append(f"The flow names steps that do not exist: {', '.join(unknown)}.")
    return problems


def flow_paths(flow: list[Mapping[str, Any]], limit: int = 256) -> list[list[str]]:
    """Every distinct list of step keys an idea could follow (capped at ``limit``)."""

    def paths(nodes: list[Mapping[str, Any]]) -> list[list[str]]:
        result: list[list[str]] = [[]]
        for node in nodes:
            if node.get("type") == "condition":
                options = paths(list(node.get("yes") or [])) + paths(list(node.get("no") or []))
                result = [head + tail for head in result for tail in options][:limit]
            else:
                result = [head + [str(node.get("key"))] for head in result]
        return result

    return paths(list(flow))
