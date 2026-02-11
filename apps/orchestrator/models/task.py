from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SubTask(BaseModel):
    id: str = Field(description="Unique ID like 'task_001'")
    title: str = Field(description="Human-readable title")
    description: str = Field(description="Detailed instructions for the coder agent")
    agent_type: Literal["coder", "tester", "reviewer"]
    dependencies: list[str] = Field(
        default_factory=list,
        description="IDs of subtasks that must complete first",
    )
    status: Literal[
        "pending", "running", "completed", "failed", "blocked", "needs_review"
    ] = "pending"
    assigned_agent_id: str | None = None
    result: dict | None = None
    error: str | None = None
    files_to_modify: list[str] = Field(
        default_factory=list,
        description="Predicted files this task will touch",
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: datetime | None = None
    completed_at: datetime | None = None


class TaskDAG(BaseModel):
    id: str
    feature_request: str = Field(description="Original natural language input")
    subtasks: list[SubTask] = Field(default_factory=list)
    edges: list[tuple[str, str]] = Field(
        default_factory=list,
        description="(from_id, to_id) dependency edges",
    )
    status: Literal[
        "planning", "executing", "reviewing", "completed", "failed"
    ] = "planning"
    created_at: datetime = Field(default_factory=datetime.utcnow)


class ExecutionPlan(BaseModel):
    dag: TaskDAG
    parallel_groups: list[list[str]] = Field(
        description="Groups of task IDs that can run in parallel",
    )
    estimated_duration_seconds: int = 0
