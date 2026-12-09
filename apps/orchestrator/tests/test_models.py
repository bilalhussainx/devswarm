from __future__ import annotations

import pytest
from pydantic import ValidationError

from models.task import ExecutionPlan, SubTask, TaskDAG
from tests.conftest import make_subtask


def test_subtask_defaults():
    task = make_subtask("task_001")
    assert task.status == "pending"
    assert task.dependencies == []
    assert task.result is None


def test_subtask_rejects_unknown_agent_type():
    with pytest.raises(ValidationError):
        SubTask(id="t", title="t", description="d", agent_type="planner")


def test_subtask_rejects_unknown_status():
    with pytest.raises(ValidationError):
        SubTask(id="t", title="t", description="d", agent_type="coder", status="done")


def test_dag_round_trips_through_json():
    dag = TaskDAG(id="dag_1", feature_request="x", subtasks=[make_subtask("a")], edges=[("a", "b")])
    restored = TaskDAG.model_validate_json(dag.model_dump_json())
    assert restored == dag


def test_execution_plan_requires_parallel_groups():
    dag = TaskDAG(id="dag_1", feature_request="x")
    with pytest.raises(ValidationError):
        ExecutionPlan(dag=dag)
