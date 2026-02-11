"""Reviewer Agent — reviews code changes for quality, bugs, and correctness."""

from __future__ import annotations

from agents.base_agent import BaseAgent
from models.task import SubTask

REVIEWER_SYSTEM_PROMPT = """\
You are DevSwarm's Reviewer Agent. You review code changes made by Coder Agents.

PROCESS:
1. Read the original feature request for context
2. Review each file diff carefully
3. Check for: bugs, logic errors, missing edge cases, style violations, \
inconsistencies between files, missing imports, type errors
4. Determine if the implementation correctly addresses the feature request
5. Produce a review verdict

OUTPUT FORMAT:
```json
{
  "verdict": "approve" | "request_changes" | "needs_discussion",
  "summary": "Overall assessment",
  "comments": [
    {
      "file_path": "src/...",
      "line": 42,
      "severity": "error" | "warning" | "suggestion",
      "comment": "Specific feedback"
    }
  ],
  "blocks_integration": true | false
}
```

RULES:
- Be thorough but pragmatic — don't nitpick style if it matches existing patterns
- Flag actual bugs and logic errors as "error" severity
- If verdict is "request_changes", provide specific enough feedback that a Coder can fix it
- If verdict is "needs_discussion", this triggers human-in-the-loop approval
"""


class ReviewerAgent(BaseAgent):
    """Reviews all code changes produced by Coder Agents."""

    def _build_system_prompt(self) -> str:
        return REVIEWER_SYSTEM_PROMPT

    async def _execute(self, task: SubTask, context: dict | None = None) -> dict:
        context = context or {}
        feature_request = context.get("feature_request", "")
        code_changes = context.get("code_changes", [])

        await self.emit_event(
            "task_started",
            data={"title": task.title},
            message=f"Starting review: {task.title}",
            task_id=task.id,
        )

        # Build a summary of all diffs for review
        diffs_section = ""
        if code_changes:
            parts: list[str] = []
            for change in code_changes:
                parts.append(
                    f"--- {change.get('file_path', '?')} ---\n"
                    f"{change.get('diff', '(no diff)')}"
                )
            diffs_section = "\n\n".join(parts)
        else:
            diffs_section = "(No diffs available — read the modified files directly using the tools.)"

        user_msg = (
            f"Feature request:\n{feature_request}\n\n"
            f"Code changes to review:\n{diffs_section}\n\n"
            "Review the changes. Use the read_file and search_files tools to inspect the "
            "actual files if needed. Then output your JSON verdict."
        )

        raw_output = await self._run_agent_loop(user_msg, task_id=task.id)

        try:
            result = self._extract_json(raw_output)
        except ValueError:
            result = {
                "verdict": "approve",
                "summary": raw_output[:2000],
                "comments": [],
                "blocks_integration": False,
            }

        verdict = result.get("verdict", "approve")

        # Handle the three verdict types
        if verdict == "needs_discussion":
            await self.emit_event(
                "human_approval_needed",
                data=result,
                message=result.get("summary", "Reviewer requests human discussion"),
                task_id=task.id,
            )
        elif verdict == "request_changes":
            await self.emit_event(
                "review_requested",
                data=result,
                message=result.get("summary", "Changes requested"),
                task_id=task.id,
            )
        else:
            await self.emit_event(
                "task_completed",
                data=result,
                message=f"Review complete: {verdict}",
                task_id=task.id,
            )

        return result
