from operator import add
from typing import Annotated, Literal, TypedDict

from models.task import ExecutionPlan


class SwarmState(TypedDict):
    # Input
    feature_request: str
    target_repo_path: str

    # Session context (local vs GitHub mode)
    session_context: dict | None  # Serialized SwarmSessionContext

    # Planning
    execution_plan: ExecutionPlan | None
    codebase_analysis: dict | None  # Summary of repo structure, key files

    # Execution tracking
    active_tasks: Annotated[list[str], add]  # Currently running task IDs
    completed_tasks: Annotated[list[str], add]  # Finished task IDs
    failed_tasks: Annotated[list[str], add]

    # Agent outputs
    code_changes: Annotated[list[dict], add]  # {task_id, file_path, diff, content}
    test_results: Annotated[list[dict], add]  # {task_id, passed, output}
    review_comments: Annotated[list[dict], add]  # {task_id, file_path, comment, severity}

    # Control flow
    needs_human_approval: bool
    human_approval_response: str | None
    replan_count: int  # Track replanning attempts (max 2)
    current_group_index: int  # Which parallel group we're executing now
    current_phase: Literal[
        "planning",
        "coding",
        "reviewing",
        "testing",
        "integrating",
        "completed",
        "failed",
    ]

    # Metadata
    events: Annotated[list[dict], add]  # All AgentEvent dicts for history
    error_log: Annotated[list[str], add]
