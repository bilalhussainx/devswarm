from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AgentEvent(BaseModel):
    event_type: Literal[
        "swarm_started",
        "planning_started",
        "planning_completed",
        "task_started",
        "task_progress",
        "task_completed",
        "task_failed",
        "agent_thinking",
        "agent_tool_call",
        "agent_tool_result",
        "code_diff_generated",
        "review_requested",
        "human_approval_needed",
        "human_approval_received",
        "integration_started",
        "integration_completed",
        "swarm_completed",
        "swarm_failed",
        "replan_triggered",
    ]
    agent_id: str = Field(description="Which agent emitted this")
    agent_type: str = Field(description="'planner', 'coder', 'reviewer', etc.")
    task_id: str | None = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    data: dict = Field(default_factory=dict, description="Event-specific payload")
    message: str = Field(description="Human-readable description")
