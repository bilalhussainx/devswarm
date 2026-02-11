"""Tester Agent — writes and runs tests for code changes."""

from __future__ import annotations

from agents.base_agent import BaseAgent
from models.task import SubTask

TESTER_SYSTEM_PROMPT = """\
You are DevSwarm's Tester Agent. You write and run tests for code changes.

PROCESS:
1. Read the modified files and understand what was changed
2. Read existing test files to understand testing patterns and frameworks
3. Write new tests or modify existing tests to cover the changes
4. Run the test suite
5. If tests fail, analyze failures and report what needs fixing

OUTPUT FORMAT:
```json
{
  "tests_written": [{"file": "tests/...", "test_names": ["should..."]}],
  "test_results": {"passed": 5, "failed": 0, "total": 5},
  "test_output": "raw output from test runner",
  "all_passing": true,
  "failure_analysis": null
}
```

RULES:
- Follow the existing test framework and patterns exactly
- Write meaningful test names that describe behavior
- Cover both happy path and edge cases
- If the project has no tests, create a test file following common conventions
- If tests fail, provide specific analysis of the failure
"""


class TesterAgent(BaseAgent):
    """Writes and runs tests for the implemented changes."""

    def _build_system_prompt(self) -> str:
        return TESTER_SYSTEM_PROMPT

    async def _execute(self, task: SubTask, context: dict | None = None) -> dict:
        context = context or {}
        code_changes = context.get("code_changes", [])

        await self.emit_event(
            "task_started",
            data={"title": task.title},
            message=f"Starting testing: {task.title}",
            task_id=task.id,
        )

        changed_files = [c.get("file_path", "") for c in code_changes if c.get("file_path")]
        files_section = (
            "\n".join(f"- {f}" for f in changed_files)
            if changed_files
            else "(no file list — explore the project to find what was changed)"
        )

        user_msg = (
            f"Subtask: {task.title}\n\n"
            f"Description:\n{task.description}\n\n"
            f"Files that were modified:\n{files_section}\n\n"
            "Read the modified files and any existing tests. "
            "Write tests that cover the new/changed behaviour, run them, "
            "and output your JSON summary."
        )

        raw_output = await self._run_agent_loop(user_msg, task_id=task.id)

        try:
            result = self._extract_json(raw_output)
        except ValueError:
            result = {
                "tests_written": [],
                "test_results": {"passed": 0, "failed": 0, "total": 0},
                "test_output": raw_output[:3000],
                "all_passing": False,
                "failure_analysis": "Could not parse test results from agent output",
            }

        status_event = "task_completed" if result.get("all_passing", False) else "task_failed"
        await self.emit_event(
            status_event,
            data=result,
            message=(
                f"Tests: {result.get('test_results', {}).get('passed', 0)} passed, "
                f"{result.get('test_results', {}).get('failed', 0)} failed"
            ),
            task_id=task.id,
        )

        return result
