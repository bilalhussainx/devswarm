"""Planner Agent — analyses the codebase and decomposes a feature request into a TaskDAG."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone

from agents.base_agent import BaseAgent
from models.task import ExecutionPlan, SubTask, TaskDAG

logger = logging.getLogger("devswarm")

PLANNER_SYSTEM_PROMPT = """\
You are DevSwarm's Planner Agent.

CRITICAL: You MUST do ONLY what the feature request asks. Nothing more.
Do NOT refactor, improve, or change anything beyond the specific request.
If the request is "change background color to crimson", you modify ONLY the CSS \
that controls that background color — typically 1 file, 1 subtask.

KEEP IT MINIMAL:
- Simple CSS/style changes = 1 subtask
- Small feature additions = 1-2 subtasks
- Medium features = 2-3 subtasks
- NEVER exceed 4 coding subtasks

OUTPUT FORMAT — output ONLY this JSON (no other text):
```json
{
  "analysis": "Brief analysis — which files need to change and why",
  "subtasks": [
    {
      "id": "task_001",
      "title": "Short title",
      "description": "Exact instructions: which file, which lines/variables to change, what the new value should be",
      "agent_type": "coder",
      "dependencies": [],
      "files_to_modify": ["src/pages/Home.css"]
    }
  ],
  "parallel_groups": [["task_001"]],
  "estimated_duration_seconds": 60
}
```

RULES:
- agent_type MUST be "coder" (testing and review happen automatically)
- ONLY modify files directly related to the feature request
- Do NOT add subtasks for testing, reviewing, refactoring, accessibility, or error handling
- Do NOT touch files that are unrelated to the request
- Include the EXACT file path and specific CSS property / code to change
- Each subtask MUST have files_to_modify with at least one file
"""


class PlannerAgent(BaseAgent):
    """Analyses the target repo and produces an ExecutionPlan."""

    def _build_system_prompt(self) -> str:
        return PLANNER_SYSTEM_PROMPT

    async def _execute(self, task: SubTask | None = None, context: dict | None = None) -> dict:
        """Run the planning pipeline.

        ``context`` must contain:
        - ``feature_request``: the natural-language feature description

        Returns a dict with the ``execution_plan`` (ExecutionPlan model).
        """
        context = context or {}
        feature_request: str = context.get("feature_request", "")

        await self.emit_event(
            "planning_started",
            data={"feature_request": feature_request},
            message=f"Starting to plan: {feature_request}",
        )

        # Include actual file tree and contents from deterministic analysis
        codebase_analysis = context.get("codebase_analysis", {})
        file_tree = ""
        file_contents = ""
        if isinstance(codebase_analysis, dict):
            file_tree = codebase_analysis.get("file_tree", "")
            files = codebase_analysis.get("files", {})
            if files:
                parts = []
                for fpath, content in files.items():
                    parts.append(f"--- {fpath} ---\n{content}")
                file_contents = "\n\n".join(parts)

        codebase_section = ""
        if file_tree:
            codebase_section += f"\n\nPROJECT STRUCTURE:\n{file_tree}"
        if file_contents:
            codebase_section += f"\n\nFILE CONTENTS:\n{file_contents}"

        user_msg = (
            f"Feature request:\n{feature_request}\n"
            f"{codebase_section}\n\n"
            "Based on the codebase above, produce an execution plan. "
            "Include specific file paths in each subtask's files_to_modify list "
            "so the coder knows exactly which files to change."
        )

        raw_output = await self._run_agent_loop(user_msg, task_id=None)

        logger.info(f"[planner] Raw LLM output length: {len(raw_output)}")
        logger.info(f"[planner] Raw output (last 500 chars): {raw_output[-500:]}")

        # Parse using the base class JSON extractor (with repair)
        try:
            plan_data = self._extract_json(raw_output)
        except ValueError as e:
            logger.error(f"[planner] JSON parsing failed: {e}")
            logger.error(f"[planner] Full output:\n{raw_output}")
            raise

        execution_plan = self._build_execution_plan(plan_data, feature_request)

        await self.emit_event(
            "planning_completed",
            data={"dag": execution_plan.dag.model_dump(mode="json")},
            message=f"Planning complete: {len(execution_plan.dag.subtasks)} subtasks created",
        )

        return {"execution_plan": execution_plan}

    # ── Model construction ──────────────────────────────────────────────

    def _build_execution_plan(self, data: dict, feature_request: str) -> ExecutionPlan:
        """Convert raw JSON dict into validated Pydantic models."""
        now = datetime.now(timezone.utc)
        dag_id = f"dag_{uuid.uuid4().hex[:8]}"

        VALID_AGENT_TYPES = {"coder", "tester", "reviewer"}

        subtasks: list[SubTask] = []
        for st in data.get("subtasks", []):
            # Sanitize agent_type — LLMs sometimes generate "planner" or other invalid types
            raw_type = st.get("agent_type", "coder")
            agent_type = raw_type if raw_type in VALID_AGENT_TYPES else "coder"

            subtasks.append(
                SubTask(
                    id=st["id"],
                    title=st["title"],
                    description=st["description"],
                    agent_type=agent_type,
                    dependencies=st.get("dependencies", []),
                    files_to_modify=st.get("files_to_modify", []),
                    status="pending",
                    created_at=now,
                )
            )

        # Drop dependencies on tasks the LLM never defined, so the DAG stays valid
        known_ids = {st.id for st in subtasks}
        for st in subtasks:
            unknown = [d for d in st.dependencies if d not in known_ids]
            if unknown:
                logger.warning(f"[planner] {st.id}: dropping unknown dependencies {unknown}")
                st.dependencies = [d for d in st.dependencies if d in known_ids]

        # Build edges from dependencies
        edges: list[tuple[str, str]] = []
        for st in subtasks:
            for dep_id in st.dependencies:
                edges.append((dep_id, st.id))

        dag = TaskDAG(
            id=dag_id,
            feature_request=feature_request,
            subtasks=subtasks,
            edges=edges,
            status="planning",
            created_at=now,
        )

        parallel_groups = self._sanitize_parallel_groups(
            data.get("parallel_groups"), subtasks
        )
        estimated = data.get("estimated_duration_seconds", 120)

        return ExecutionPlan(
            dag=dag,
            parallel_groups=parallel_groups,
            estimated_duration_seconds=estimated,
        )

    @staticmethod
    def _sanitize_parallel_groups(
        raw_groups: object, subtasks: list[SubTask]
    ) -> list[list[str]]:
        """Make sure every subtask runs exactly once.

        LLMs sometimes reference task IDs that don't exist, list a task twice,
        or forget a task entirely. A forgotten task would silently never run,
        so missing tasks are added at the end. Groups are then shifted so that
        every task runs after all of its dependencies.
        """
        known_ids = [st.id for st in subtasks]
        known = set(known_ids)
        seen: set[str] = set()
        groups: list[list[str]] = []

        if isinstance(raw_groups, list):
            for group in raw_groups:
                if not isinstance(group, list):
                    continue
                clean = [
                    tid for tid in group
                    if isinstance(tid, str) and tid in known and tid not in seen
                ]
                seen.update(clean)
                if clean:
                    groups.append(clean)

        missing = [tid for tid in known_ids if tid not in seen]
        if missing:
            logger.warning(f"[planner] tasks missing from parallel_groups, appending: {missing}")

        # Proposed group index per task: the LLM's, or "after everything" if missing.
        proposed = {tid: i for i, group in enumerate(groups) for tid in group}
        for tid in missing:
            proposed[tid] = len(groups)

        deps = {
            st.id: [d for d in st.dependencies if d in known and d != st.id]
            for st in subtasks
        }
        final: dict[str, int] = {}

        def place(tid: str, visiting: set[str]) -> int:
            if tid in final:
                return final[tid]
            visiting.add(tid)
            earliest = 0
            for dep in deps[tid]:
                if dep in visiting:  # dependency cycle: ignore that edge
                    continue
                earliest = max(earliest, place(dep, visiting) + 1)
            visiting.discard(tid)
            final[tid] = max(proposed[tid], earliest)
            return final[tid]

        for tid in known_ids:
            place(tid, set())

        ordered = sorted(set(final.values()))
        return [
            [tid for tid in known_ids if final[tid] == idx] for idx in ordered
        ]
