"""Turning raw planner JSON into a validated ExecutionPlan."""

from __future__ import annotations

from agents.planner import PlannerAgent

FEATURE = "Make the header crimson"


def build(data: dict):
    # _build_execution_plan does not touch the LLM, so skip __init__.
    agent = PlannerAgent.__new__(PlannerAgent)
    return agent._build_execution_plan(data, FEATURE)


def subtask(task_id: str, **extra) -> dict:
    return {"id": task_id, "title": task_id, "description": "do it", **extra}


def test_builds_a_plan_with_edges_from_dependencies():
    plan = build({
        "subtasks": [subtask("t1"), subtask("t2", dependencies=["t1"])],
        "parallel_groups": [["t1"], ["t2"]],
        "estimated_duration_seconds": 90,
    })
    assert [st.id for st in plan.dag.subtasks] == ["t1", "t2"]
    assert plan.dag.edges == [("t1", "t2")]
    assert plan.parallel_groups == [["t1"], ["t2"]]
    assert plan.estimated_duration_seconds == 90
    assert plan.dag.feature_request == FEATURE


def test_invalid_agent_types_fall_back_to_coder():
    plan = build({"subtasks": [subtask("t1", agent_type="planner")]})
    assert plan.dag.subtasks[0].agent_type == "coder"


def test_default_groups_run_everything_together():
    plan = build({"subtasks": [subtask("t1"), subtask("t2")]})
    assert plan.parallel_groups == [["t1", "t2"]]


def test_tasks_missing_from_groups_are_still_scheduled():
    plan = build({"subtasks": [subtask("t1"), subtask("t2"), subtask("t3")], "parallel_groups": [["t1"]]})
    assert plan.parallel_groups == [["t1"], ["t2", "t3"]]


def test_unknown_and_duplicate_ids_are_removed_from_groups():
    plan = build({
        "subtasks": [subtask("t1"), subtask("t2")],
        "parallel_groups": [["t1", "ghost"], ["t1", "t2"], ["ghost"], "not-a-list"],
    })
    assert plan.parallel_groups == [["t1"], ["t2"]]


def test_dependencies_on_unknown_tasks_are_dropped():
    plan = build({"subtasks": [subtask("t1", dependencies=["ghost"])]})
    assert plan.dag.subtasks[0].dependencies == []
    assert plan.dag.edges == []


def test_empty_plan():
    plan = build({})
    assert plan.dag.subtasks == []
    assert plan.parallel_groups == []


def test_missing_task_is_scheduled_before_tasks_that_depend_on_it():
    plan = build({
        "subtasks": [subtask("t1"), subtask("t2", dependencies=["t1"])],
        "parallel_groups": [["t2"]],
    })
    assert plan.parallel_groups == [["t1"], ["t2"]]


def test_groups_that_break_dependencies_are_shifted():
    plan = build({
        "subtasks": [subtask("t1"), subtask("t2", dependencies=["t1"]), subtask("t3")],
        "parallel_groups": [["t1", "t2", "t3"]],
    })
    assert plan.parallel_groups == [["t1", "t3"], ["t2"]]


def test_dependency_cycles_do_not_hang():
    plan = build({
        "subtasks": [subtask("t1", dependencies=["t2"]), subtask("t2", dependencies=["t1"])],
        "parallel_groups": [["t1", "t2"]],
    })
    assert sorted(t for g in plan.parallel_groups for t in g) == ["t1", "t2"]
