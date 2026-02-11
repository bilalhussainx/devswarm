"""Session context for a swarm run.

Determines whether tools operate on a local filesystem or a remote
GitHub repository.  Passed through the LangGraph state so every node
can build the right tool set.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass
class SwarmSessionContext:
    mode: Literal["local", "github"] = "local"

    # GitHub fields (only used when mode == "github")
    github_token: str = ""
    github_owner: str = ""
    github_repo: str = ""
    github_branch: str = "main"

    # Auth / tracking
    user_id: str | None = None
    task_db_id: str | None = None  # AgentTask row ID for persistence

    # Local mode
    local_path: str | None = None  # Overrides settings.TARGET_REPO_PATH

    def to_dict(self) -> dict:
        """Serialize for LangGraph state (must be JSON-compatible)."""
        return {
            "mode": self.mode,
            "github_token": self.github_token,
            "github_owner": self.github_owner,
            "github_repo": self.github_repo,
            "github_branch": self.github_branch,
            "user_id": self.user_id,
            "task_db_id": self.task_db_id,
            "local_path": self.local_path,
        }

    @classmethod
    def from_dict(cls, data: dict | None) -> SwarmSessionContext:
        """Deserialize from LangGraph state."""
        if not data:
            return cls()
        return cls(
            mode=data.get("mode", "local"),
            github_token=data.get("github_token", ""),
            github_owner=data.get("github_owner", ""),
            github_repo=data.get("github_repo", ""),
            github_branch=data.get("github_branch", "main"),
            user_id=data.get("user_id"),
            task_db_id=data.get("task_db_id"),
            local_path=data.get("local_path"),
        )
