from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.domains.configuration.schemas import WorkflowVersionCreate
from app.domains.ideas.route_flow import (
    flow_paths,
    flow_step_keys,
    idea_facts,
    route_for,
    validate_flow,
)

STAGES = [
    {"key": "rm", "name": "Reporting manager"},
    {"key": "finance", "name": "Finance"},
    {"key": "capex_board", "name": "Capex board", "parallel_with_previous": True},
    {"key": "oe", "name": "OE head"},
]
FLOW = [
    {"type": "step", "key": "rm"},
    {
        "type": "condition",
        "key": "is_project",
        "name": "Is it a project?",
        "rules": [{"field": "idea_type", "operator": "is_any_of", "values": ["project"]}],
        "yes": [
            {"type": "step", "key": "finance"},
            {
                "type": "condition",
                "key": "is_capex",
                "name": "Capex?",
                "rules": [
                    {
                        "field": "project_category",
                        "operator": "is_any_of",
                        "values": ["Capex Project"],
                    }
                ],
                "yes": [{"type": "step", "key": "capex_board"}],
                "no": [],
            },
        ],
        "no": [],
    },
    {"type": "step", "key": "oe"},
]


def idea(**values: object) -> SimpleNamespace:
    base = {
        "idea_type": "kaizen",
        "project_category": None,
        "impacts": [],
        "site_id": None,
        "department_id": None,
        "category_id": None,
    }
    return SimpleNamespace(**{**base, **values})


def keys(route: list[dict]) -> list[str]:
    return [str(stage["key"]) for stage in route]


def test_kaizen_skips_the_project_branch() -> None:
    assert keys(route_for(STAGES, FLOW, idea_facts(idea()))) == ["rm", "oe"]


def test_project_and_nested_capex_condition() -> None:
    project = idea_facts(idea(idea_type="project", project_category="Improvement Project"))
    assert keys(route_for(STAGES, FLOW, project)) == ["rm", "finance", "oe"]
    capex = idea_facts(idea(idea_type="project", project_category="Capex Project"))
    route = route_for(STAGES, FLOW, capex)
    assert keys(route) == ["rm", "finance", "capex_board", "oe"]
    assert route[2]["parallel_with_previous"] is True


def test_first_step_of_a_route_is_never_parallel() -> None:
    flow = [
        {
            "type": "condition",
            "key": "c",
            "name": "Capex?",
            "rules": [{"field": "idea_type", "operator": "is_any_of", "values": ["project"]}],
            "yes": [{"type": "step", "key": "capex_board"}],
            "no": [{"type": "step", "key": "rm"}],
        },
        {"type": "step", "key": "finance"},
        {"type": "step", "key": "oe"},
    ]
    route = route_for(STAGES, flow, idea_facts(idea(idea_type="project")))
    assert keys(route)[0] == "capex_board"
    assert route[0]["parallel_with_previous"] is False


def test_pillar_rule_any_and_none_of() -> None:
    flow = [
        {
            "type": "condition",
            "key": "safety",
            "name": "Safety idea?",
            "match": "any",
            "rules": [
                {"field": "impacts", "operator": "is_any_of", "values": ["safety"]},
                {"field": "idea_type", "operator": "is_none_of", "values": ["kaizen"]},
            ],
            "yes": [{"type": "step", "key": "finance"}],
            "no": [{"type": "step", "key": "oe"}],
        },
        {"type": "step", "key": "rm"},
        {"type": "step", "key": "capex_board"},
    ]
    stages = [{**stage, "parallel_with_previous": False} for stage in STAGES]
    assert keys(route_for(stages, flow, idea_facts(idea(impacts=["safety", "cost"]))))[0] == (
        "finance"
    )
    assert keys(route_for(stages, flow, idea_facts(idea(impacts=["cost"]))))[0] == "oe"


def test_no_flow_means_every_step_in_order() -> None:
    assert keys(route_for(STAGES, [], idea_facts(idea()))) == ["rm", "finance", "capex_board", "oe"]


def test_paths_and_validation() -> None:
    assert flow_step_keys(FLOW) == ["rm", "finance", "capex_board", "oe"]
    assert sorted(flow_paths(FLOW)) == sorted(
        [["rm", "finance", "capex_board", "oe"], ["rm", "finance", "oe"], ["rm", "oe"]]
    )
    assert validate_flow(FLOW, [stage["key"] for stage in STAGES]) == []
    missing = validate_flow(FLOW[:1], [stage["key"] for stage in STAGES])
    assert any("missing" in problem for problem in missing)
    empty_rule = [{**FLOW[1], "rules": []}, FLOW[0], FLOW[2]]
    assert any(
        "at least one rule" in p
        for p in validate_flow(empty_rule, ["rm", "finance", "capex_board", "oe"])
    )


def test_schema_rejects_a_flow_that_drops_a_step() -> None:
    stage = {"name": "Step", "source": "group", "group_id": "00000000-0000-0000-0000-000000000001"}
    with pytest.raises(ValidationError, match="Place every step"):
        WorkflowVersionCreate(
            stages=[{**stage, "key": "aa"}, {**stage, "key": "bb"}],
            flow=[{"type": "step", "key": "aa"}],
        )
