from __future__ import annotations

import pytest

from models.task import ExecutionPlan, SubTask, TaskDAG


def make_subtask(task_id: str, agent_type: str = "coder", deps: list[str] | None = None) -> SubTask:
    return SubTask(
        id=task_id,
        title=f"Task {task_id}",
        description="Change something",
        agent_type=agent_type,
        dependencies=deps or [],
        files_to_modify=["src/app.css"],
    )


def make_plan(groups: list[list[str]], agent_types: dict[str, str] | None = None) -> ExecutionPlan:
    agent_types = agent_types or {}
    ids = [tid for group in groups for tid in group]
    subtasks = [make_subtask(tid, agent_types.get(tid, "coder")) for tid in ids]
    dag = TaskDAG(id="dag_test", feature_request="Make the header crimson", subtasks=subtasks)
    return ExecutionPlan(dag=dag, parallel_groups=groups)


@pytest.fixture
def base_state() -> dict:
    """A minimal SwarmState-shaped dict; tests override what they need."""
    return {
        "feature_request": "Make the header crimson",
        "target_repo_path": "/tmp/repo",
        "execution_plan": make_plan([["task_001"], ["task_002"]]),
        "current_group_index": 0,
        "current_phase": "coding",
        "replan_count": 0,
        "events": [],
        "test_results": [],
        "human_approval_response": None,
    }
