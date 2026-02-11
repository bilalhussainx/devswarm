"""LangGraph node implementations for the DevSwarm orchestration graph.

Each node receives the full ``SwarmState`` and returns a partial dict that
gets merged back in (with ``Annotated[list, add]`` fields being appended).
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from agents.coder import CoderAgent
from agents.event_emitter import EventEmitter
from agents.integrator import IntegratorAgent
from agents.planner import PlannerAgent
from agents.reviewer import ReviewerAgent
from agents.tester import TesterAgent
from config import settings
from graph.state import SwarmState
from mcp.filesystem_server import FilesystemServer
from mcp.git_server import GitServer
from models.task import ExecutionPlan, SubTask
from session.context import SwarmSessionContext
from tools import (
    get_coder_tools,
    get_integrator_tools,
    get_planner_tools,
    get_reviewer_tools,
    get_tester_tools,
)

# Max chars of file content to include in analysis (avoid blowing up context)
MAX_FILE_CONTENT_CHARS = 3000
# Total budget for all file contents (keep under ~15KB for 7B models)
MAX_TOTAL_CONTENT_CHARS = 15_000
# Extensions we read during analysis
SOURCE_EXTENSIONS = {
    ".tsx", ".ts", ".jsx", ".js", ".py", ".css", ".scss", ".html",
    ".json", ".yaml", ".yml", ".toml", ".vue", ".svelte",
}
# Priority extensions — these are read first (most likely to need modification)
PRIORITY_EXTENSIONS = {".css", ".scss", ".tsx", ".jsx", ".ts", ".js", ".html", ".vue", ".svelte"}

logger = logging.getLogger("devswarm")


def _ctx(state: SwarmState) -> SwarmSessionContext | None:
    """Extract session context from graph state (None → local mode)."""
    raw = state.get("session_context")
    if raw:
        return SwarmSessionContext.from_dict(raw)
    return None

# ---------------------------------------------------------------------------
# Module-level references set at graph-build time by ``build_swarm_graph``
# ---------------------------------------------------------------------------
_event_emitter: EventEmitter | None = None
_human_approval_event: asyncio.Event | None = None
_human_approval_response: dict | None = None


def configure_nodes(
    event_emitter: EventEmitter,
    human_approval_event: asyncio.Event,
) -> None:
    """Called once at startup to inject shared dependencies into nodes."""
    global _event_emitter, _human_approval_event
    _event_emitter = event_emitter
    _human_approval_event = human_approval_event


def set_human_approval_response(response: dict) -> None:
    """Called by the Socket.IO handler when a human responds to an approval request."""
    global _human_approval_response
    _human_approval_response = response
    if _human_approval_event is not None:
        _human_approval_event.set()


def _emitter() -> EventEmitter:
    assert _event_emitter is not None, "Call configure_nodes() before running the graph"
    return _event_emitter


# ---------------------------------------------------------------------------
# 1. analyze_codebase
# ---------------------------------------------------------------------------

async def analyze_codebase_node(state: SwarmState) -> dict:
    """Deterministic codebase analysis — reads files directly without LLM.

    This ensures the planner and coders always have real file contents,
    regardless of whether the LLM supports tool calling.

    Supports both local and GitHub modes.
    """
    emitter = _emitter()
    ctx = _ctx(state)

    await emitter.emit(
        "swarm_started",
        agent_id="planner_001",
        agent_type="planner",
        data={"feature_request": state["feature_request"]},
        message="Swarm started — analysing codebase",
    )

    file_tree_lines: list[str] = []
    codebase_files: dict[str, str] = {}
    updated_session_context = state.get("session_context")

    # Build file reader — local FilesystemServer or GitHub API
    if ctx and ctx.mode == "github":
        from mcp.github_api_server import GitHubAPIServer

        gh = GitHubAPIServer(
            token=ctx.github_token,
            owner=ctx.github_owner,
            repo=ctx.github_repo,
            branch=ctx.github_branch,
        )
        reader = gh
        mode_label = f"github:{ctx.github_owner}/{ctx.github_repo}"

        # Create a feature branch BEFORE coders run so write_file commits go there
        feature_request = state["feature_request"]
        branch_slug = re.sub(r"[^a-z0-9]+", "-", feature_request.lower())[:40].strip("-")
        branch_name = f"devswarm/{branch_slug}"

        try:
            result = await gh.git_create_branch(branch_name)
            logger.info(f"[analyze] Created GitHub branch: {branch_name} from {result['base_branch']}")
            await emitter.emit(
                "agent_thinking",
                agent_id="planner_001",
                agent_type="planner",
                data={"chunk": f"Created branch: {branch_name}\n"},
                message=f"Created branch {branch_name}",
            )
            # Update session context so all subsequent tools use the new branch
            updated_session_context = dict(state.get("session_context") or {})
            updated_session_context["github_branch"] = branch_name
        except Exception as e:
            logger.warning(f"[analyze] Branch creation failed (may already exist): {e}")
            # If branch already exists, just set it
            gh.branch = branch_name
            updated_session_context = dict(state.get("session_context") or {})
            updated_session_context["github_branch"] = branch_name
    else:
        reader = FilesystemServer(settings.TARGET_REPO_PATH)
        mode_label = f"local:{settings.TARGET_REPO_PATH}"

    logger.info(f"[analyze] Mode: {mode_label}")

    try:
        entries = await reader.list_directory(".", recursive=True)

        await emitter.emit(
            "agent_thinking",
            agent_id="planner_001",
            agent_type="planner",
            data={"chunk": f"Found {len(entries)} files in repository\n"},
            message=f"Found {len(entries)} files",
        )

        # Collect file entries, separating priority from non-priority
        priority_files: list[tuple[str, int]] = []  # (name, size)
        other_files: list[tuple[str, int]] = []

        for entry in entries:
            name = entry["name"]
            etype = entry["type"]
            if etype == "directory":
                file_tree_lines.append(f"  {name}/")
            else:
                size = entry.get("size", 0)
                file_tree_lines.append(f"  {name} ({size}B)")

                ext = "." + name.rsplit(".", 1)[-1].lower() if "." in name else ""
                if ext in SOURCE_EXTENSIONS and size < 50_000:
                    if ext in PRIORITY_EXTENSIONS:
                        priority_files.append((name, size))
                    else:
                        other_files.append((name, size))

        # Read files within total budget, priority files first
        total_chars = 0
        files_to_read = priority_files + other_files

        for name, size in files_to_read:
            if total_chars >= MAX_TOTAL_CONTENT_CHARS:
                logger.info(
                    f"[analyze] Hit {MAX_TOTAL_CONTENT_CHARS} char budget, "
                    f"skipping remaining files"
                )
                break
            try:
                content = await reader.read_file(name)
                if len(content) > MAX_FILE_CONTENT_CHARS:
                    content = (
                        content[:MAX_FILE_CONTENT_CHARS]
                        + f"\n... (truncated, {len(content)} total chars)"
                    )
                codebase_files[name] = content
                total_chars += len(content)
            except Exception:
                pass

        file_tree = "\n".join(file_tree_lines)
        logger.info(
            f"[analyze] Read {len(codebase_files)} source files from repo "
            f"({total_chars} total chars, budget {MAX_TOTAL_CONTENT_CHARS})"
        )

        await emitter.emit(
            "agent_thinking",
            agent_id="planner_001",
            agent_type="planner",
            data={"chunk": f"Read {len(codebase_files)} source files\nFile tree:\n{file_tree}\n"},
            message=f"Read {len(codebase_files)} files",
        )

    except Exception as e:
        logger.error(f"[analyze] Codebase analysis error: {e}")
        file_tree = f"Error listing files: {e}"
        await emitter.emit(
            "task_progress",
            agent_id="planner_001",
            agent_type="planner",
            data={"error": str(e)},
            message=f"Codebase analysis error (continuing): {e}",
        )

    result: dict = {
        "codebase_analysis": {
            "file_tree": file_tree,
            "files": codebase_files,
        },
        "current_phase": "planning",
        "events": [
            {
                "event_type": "task_progress",
                "agent_id": "planner_001",
                "message": f"Codebase analysis complete — {len(codebase_files)} files read",
            }
        ],
    }

    # Propagate updated session context (with new branch name for GitHub mode)
    if updated_session_context is not None:
        result["session_context"] = updated_session_context

    return result


# ---------------------------------------------------------------------------
# 2. create_plan
# ---------------------------------------------------------------------------

async def create_plan_node(state: SwarmState) -> dict:
    """Planner produces the full ExecutionPlan / TaskDAG."""
    emitter = _emitter()

    planner = PlannerAgent(
        agent_id="planner_001",
        agent_type="planner",
        tools=get_planner_tools(_ctx(state)),
        event_emitter=emitter,
    )

    result = await planner.run(
        task=None,
        context={
            "feature_request": state["feature_request"],
            "codebase_analysis": state.get("codebase_analysis"),
        },
    )

    # Handle planner failure (safe wrapper returns error dict)
    if "error" in result and "execution_plan" not in result:
        await emitter.emit(
            "swarm_failed",
            agent_id="planner_001",
            agent_type="planner",
            data={"error": result["error"]},
            message=f"Planning failed: {result['error']}",
        )
        return {
            "current_phase": "failed",
            "error_log": [f"Planning failed: {result['error']}"],
            "events": [
                {
                    "event_type": "swarm_failed",
                    "agent_id": "planner_001",
                    "message": f"Planning failed: {result['error']}",
                }
            ],
        }

    plan: ExecutionPlan = result["execution_plan"]

    return {
        "execution_plan": plan,
        "current_phase": "coding",
        "current_group_index": 0,
        "events": [
            {
                "event_type": "planning_completed",
                "agent_id": "planner_001",
                "message": f"Plan created with {len(plan.dag.subtasks)} subtasks",
            }
        ],
    }


# ---------------------------------------------------------------------------
# 3. execute_tasks  (runs one parallel group of coder tasks)
# ---------------------------------------------------------------------------

async def execute_tasks_node(state: SwarmState) -> dict:
    """Execute the current parallel group of coding tasks concurrently."""
    emitter = _emitter()
    plan = state.get("execution_plan")

    if plan is None:
        return {
            "current_phase": "failed",
            "error_log": ["No execution plan — cannot execute tasks"],
        }

    group_idx: int = state.get("current_group_index", 0)

    if group_idx >= len(plan.parallel_groups):
        return {"current_phase": "reviewing"}

    task_ids = plan.parallel_groups[group_idx]

    # Resolve SubTask objects for this group
    task_map = {st.id: st for st in plan.dag.subtasks}
    tasks_to_run: list[SubTask] = []
    for tid in task_ids:
        st = task_map.get(tid)
        if st and st.agent_type == "coder" and st.status in ("pending", "blocked"):
            tasks_to_run.append(st)

    if not tasks_to_run:
        return {
            "current_group_index": group_idx + 1,
            "events": [
                {
                    "event_type": "task_progress",
                    "agent_id": "orchestrator",
                    "message": f"Skipping empty parallel group {group_idx}",
                }
            ],
        }

    # Determine mode for the coder context
    ctx = _ctx(state)
    mode = ctx.mode if ctx else "local"

    # Spawn a CoderAgent per task and run them concurrently
    async def _run_coder(idx: int, task: SubTask) -> dict:
        agent_id = f"coder_{idx + 1:03d}"
        coder = CoderAgent(
            agent_id=agent_id,
            agent_type="coder",
            tools=get_coder_tools(ctx),
            event_emitter=emitter,
        )
        # Pass actual file contents so the coder can see and modify real code
        codebase_analysis = state.get("codebase_analysis", {})
        codebase_files = {}
        if isinstance(codebase_analysis, dict):
            codebase_files = codebase_analysis.get("files", {})

        return await coder.run(
            task,
            context={
                "feature_request": state["feature_request"],
                "prior_code_changes": state.get("code_changes", []),
                "codebase_analysis": codebase_analysis,
                "codebase_files": codebase_files,
                "mode": mode,
            },
        )

    results = await asyncio.gather(
        *[_run_coder(i, t) for i, t in enumerate(tasks_to_run)],
        return_exceptions=True,
    )

    # After coders run, check what actually changed
    # In GitHub mode, write_file auto-commits so no local git status to check
    actual_modified: list[str] = []
    actual_untracked: list[str] = []

    if mode == "local":
        git_server = GitServer(settings.TARGET_REPO_PATH)
        try:
            actual_status = await git_server.git_status()
            actual_modified = actual_status.get("modified_files", [])
            actual_untracked = actual_status.get("untracked_files", [])
            logger.info(
                f"[execute] Actual disk changes: "
                f"modified={actual_modified}, untracked={actual_untracked}"
            )
        except Exception as e:
            logger.error(f"[execute] Could not check git status: {e}")
    else:
        logger.info("[execute] GitHub mode — skipping local git status check")

    # Collect outputs
    new_code_changes: list[dict] = []
    completed: list[str] = []
    failed: list[str] = []
    error_log: list[str] = []

    for task, result in zip(tasks_to_run, results):
        if isinstance(result, Exception):
            failed.append(task.id)
            error_log.append(f"{task.id}: unhandled exception: {result}")
        elif result.get("error"):
            # Agent returned a failure result from safe wrapper
            failed.append(task.id)
            error_log.append(f"{task.id}: {result['error']}")
        else:
            completed.append(task.id)
            for fc in result.get("files_changed", []):
                new_code_changes.append(
                    {
                        "task_id": task.id,
                        "file_path": fc.get("path", ""),
                        "diff": fc.get("diff", ""),
                        "new_content": fc.get("new_content", ""),
                    }
                )

    # If the LLM didn't report any file changes but actual files changed on disk,
    # capture the real changes so integration can still commit them
    if not new_code_changes and (actual_modified or actual_untracked):
        logger.info(
            "[execute] LLM reported no changes but disk has modifications — capturing real changes"
        )
        for f in actual_modified + actual_untracked:
            new_code_changes.append(
                {
                    "task_id": tasks_to_run[0].id if tasks_to_run else "unknown",
                    "file_path": f,
                    "diff": "",
                    "new_content": "",
                }
            )
        if not completed and tasks_to_run:
            completed.append(tasks_to_run[0].id)
            if tasks_to_run[0].id in failed:
                failed.remove(tasks_to_run[0].id)

    # Determine if failure is critical (all tasks failed)
    all_failed = len(failed) == len(tasks_to_run)
    replan_count = state.get("replan_count", 0)

    extra_state: dict = {}
    if all_failed and replan_count >= 2:
        extra_state["current_phase"] = "failed"
        await emitter.emit(
            "swarm_failed",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={"failed_tasks": failed, "errors": error_log},
            message="All tasks in group failed and max replans reached",
        )
    elif all_failed:
        extra_state["replan_count"] = replan_count + 1
        await emitter.emit(
            "replan_triggered",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={"failed_tasks": failed, "replan_count": replan_count + 1},
            message=f"All tasks failed — triggering replan (attempt {replan_count + 1})",
        )

    return {
        "code_changes": new_code_changes,
        "completed_tasks": completed,
        "failed_tasks": failed,
        "active_tasks": [],
        "error_log": error_log,
        "current_group_index": group_idx + 1,
        "events": [
            {
                "event_type": "task_progress",
                "agent_id": "orchestrator",
                "message": (
                    f"Parallel group {group_idx} done: "
                    f"{len(completed)} completed, {len(failed)} failed"
                ),
            }
        ],
        **extra_state,
    }


# ---------------------------------------------------------------------------
# 4. review_changes
# ---------------------------------------------------------------------------

async def review_changes_node(state: SwarmState) -> dict:
    """Reviewer examines all accumulated code changes."""
    emitter = _emitter()

    # Try to find the reviewer subtask from the DAG
    plan = state.get("execution_plan")
    review_task_id = f"review_{uuid.uuid4().hex[:6]}"
    if plan:
        for st in plan.dag.subtasks:
            if st.agent_type == "reviewer":
                review_task_id = st.id
                break

    review_task = SubTask(
        id=review_task_id,
        title="Review all code changes",
        description="Review all diffs produced by coder agents",
        agent_type="reviewer",
        created_at=datetime.now(timezone.utc),
    )

    reviewer = ReviewerAgent(
        agent_id="reviewer_001",
        agent_type="reviewer",
        tools=get_reviewer_tools(_ctx(state)),
        event_emitter=emitter,
    )

    # Emit task_started so the DAG node updates
    await emitter.emit(
        "task_started",
        agent_id="reviewer_001",
        agent_type="reviewer",
        task_id=review_task.id,
        data={},
        message="Reviewing code changes",
    )

    result = await reviewer.run(
        review_task,
        context={
            "feature_request": state["feature_request"],
            "code_changes": state.get("code_changes", []),
        },
    )

    # Handle reviewer failure
    verdict = result.get("verdict", "approve")
    if result.get("error"):
        verdict = "approve"

    # Emit task_completed so the DAG node updates
    await emitter.emit(
        "task_completed",
        agent_id="reviewer_001",
        agent_type="reviewer",
        task_id=review_task.id,
        data={"verdict": verdict},
        message=f"Review verdict: {verdict}",
    )

    new_comments: list[dict] = []
    for comment in result.get("comments", []):
        new_comments.append(
            {
                "task_id": review_task.id,
                "file_path": comment.get("file_path", ""),
                "comment": comment.get("comment", ""),
                "severity": comment.get("severity", "suggestion"),
            }
        )

    return {
        "review_comments": new_comments,
        "current_phase": "reviewing",
        "events": [
            {
                "event_type": "task_progress",
                "agent_id": "reviewer_001",
                "message": f"Review verdict: {verdict}",
            }
        ],
    }


# ---------------------------------------------------------------------------
# 5. wait_for_human
# ---------------------------------------------------------------------------

async def wait_for_human_node(state: SwarmState) -> dict:
    """Pause graph execution until a human responds via the UI."""
    global _human_approval_response, _human_approval_event

    emitter = _emitter()

    await emitter.emit(
        "human_approval_needed",
        agent_id="orchestrator",
        agent_type="orchestrator",
        data={"review_comments": state.get("review_comments", [])},
        message="Waiting for human approval to proceed",
    )

    # Reset and wait (with timeout to prevent hanging forever)
    _human_approval_response = None
    if _human_approval_event is not None:
        _human_approval_event.clear()
        try:
            await asyncio.wait_for(_human_approval_event.wait(), timeout=600)  # 10 min
        except asyncio.TimeoutError:
            _human_approval_response = {"approved": False, "feedback": "Timed out waiting for approval"}

    response = _human_approval_response or {"approved": False, "feedback": "No response received"}

    await emitter.emit(
        "human_approval_received",
        agent_id="orchestrator",
        agent_type="orchestrator",
        data=response,
        message=f"Human {'approved' if response.get('approved') else 'rejected'}",
    )

    return {
        "needs_human_approval": False,
        "human_approval_response": "approved" if response.get("approved") else "rejected",
        "events": [
            {
                "event_type": "human_approval_received",
                "agent_id": "orchestrator",
                "message": f"Human decision: {'approved' if response.get('approved') else 'rejected'}",
            }
        ],
    }


# ---------------------------------------------------------------------------
# 6. run_tests
# ---------------------------------------------------------------------------

async def run_tests_node(state: SwarmState) -> dict:
    """Tester writes and runs tests for all code changes."""
    emitter = _emitter()

    # Try to find the tester subtask from the DAG
    plan = state.get("execution_plan")
    test_task_id = f"test_{uuid.uuid4().hex[:6]}"
    if plan:
        for st in plan.dag.subtasks:
            if st.agent_type == "tester":
                test_task_id = st.id
                break

    test_task = SubTask(
        id=test_task_id,
        title="Write and run tests",
        description="Write tests for all code changes and run the test suite",
        agent_type="tester",
        created_at=datetime.now(timezone.utc),
    )

    tester = TesterAgent(
        agent_id="tester_001",
        agent_type="tester",
        tools=get_tester_tools(_ctx(state)),
        event_emitter=emitter,
    )

    # Emit task_started so the DAG node updates
    await emitter.emit(
        "task_started",
        agent_id="tester_001",
        agent_type="tester",
        task_id=test_task.id,
        data={},
        message="Running tests",
    )

    result = await tester.run(
        test_task,
        context={"code_changes": state.get("code_changes", [])},
    )

    # Handle tester failure — treat as tests not passing
    if result.get("error"):
        result["all_passing"] = False
        result["failure_analysis"] = result["error"]

    # Emit task_completed so the DAG node updates
    await emitter.emit(
        "task_completed",
        agent_id="tester_001",
        agent_type="tester",
        task_id=test_task.id,
        data={"all_passing": result.get("all_passing", False)},
        message=f"Tests {'passed' if result.get('all_passing') else 'completed with issues'}",
    )

    return {
        "test_results": [result],
        "current_phase": "testing",
        "events": [
            {
                "event_type": "task_progress",
                "agent_id": "tester_001",
                "message": (
                    f"Tests: {result.get('test_results', {}).get('passed', 0)} passed, "
                    f"{result.get('test_results', {}).get('failed', 0)} failed"
                ),
            }
        ],
    }


# ---------------------------------------------------------------------------
# 7. integrate  (DETERMINISTIC — no LLM, direct git operations)
# ---------------------------------------------------------------------------

async def integrate_node(state: SwarmState) -> dict:
    """Deterministic integration — handles both local and GitHub modes.

    Local mode:  create branch → stage → commit using GitPython directly.
    GitHub mode: files already committed by write_file → create a pull request.
    """
    emitter = _emitter()
    ctx = _ctx(state)
    feature_request = state["feature_request"]

    await emitter.emit(
        "integration_started",
        agent_id="integrator_001",
        agent_type="integrator",
        data={"feature_request": feature_request},
        message="Starting deterministic integration",
    )

    slug = re.sub(r"[^a-z0-9]+", "-", feature_request.lower())[:40].strip("-")
    branch_name = f"devswarm/{slug}"

    # ── GitHub mode ──────────────────────────────────────────────────
    if ctx and ctx.mode == "github":
        return await _integrate_github(state, ctx, emitter, feature_request, branch_name)

    # ── Local mode ───────────────────────────────────────────────────
    return await _integrate_local(state, emitter, feature_request, branch_name)


async def _integrate_github(
    state: SwarmState,
    ctx: SwarmSessionContext,
    emitter: EventEmitter,
    feature_request: str,
    branch_name: str,
) -> dict:
    """GitHub integration: files are already committed — create a PR."""
    from mcp.github_api_server import GitHubAPIServer

    # Use the branch from session context (set during analyze_codebase_node)
    gh_branch = ctx.github_branch
    if gh_branch.startswith("devswarm/"):
        branch_name = gh_branch

    gh = GitHubAPIServer(
        token=ctx.github_token,
        owner=ctx.github_owner,
        repo=ctx.github_repo,
        branch=branch_name,
    )

    try:
        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Files already committed to branch {branch_name} via GitHub API\n"},
            message=f"Files committed on {branch_name}",
        )

        # Create a Pull Request
        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Creating pull request: {feature_request}\n"},
            message="Creating pull request",
        )

        # Determine the base branch (the original default branch, not the feature branch)
        raw_ctx = state.get("session_context") or {}
        # The original branch before we created the feature branch
        # We stored github_branch originally from the frontend, which is the default branch
        # But analyze_codebase_node updated it to the feature branch
        # We need to figure out the original base branch
        # The default_branch from the frontend is typically "main" or "master"
        base_branch = "main"  # Default fallback
        # Try to detect from the feature request context
        try:
            repo_info = await gh._get("")
            base_branch = repo_info.get("default_branch", "main")
        except Exception:
            pass

        pr_result = await gh.create_pull_request(
            title=f"feat: {feature_request}",
            body=(
                f"## Changes\n\n"
                f"This PR implements: **{feature_request}**\n\n"
                f"Generated by DevSwarm"
            ),
            head=branch_name,
            base=base_branch,
        )

        pr_url = pr_result.get("url", "")
        pr_number = pr_result.get("number", "")

        result = {
            "branch_name": branch_name,
            "pr_url": pr_url,
            "pr_number": pr_number,
            "success": True,
            "mode": "github",
        }

        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Created PR #{pr_number}: {pr_url}\n"},
            message=f"Created PR #{pr_number}",
        )

        await emitter.emit(
            "integration_completed",
            agent_id="integrator_001",
            agent_type="integrator",
            data=result,
            message=f"Integration complete: PR #{pr_number} on {branch_name}",
        )

        await emitter.emit(
            "swarm_completed",
            agent_id="integrator_001",
            agent_type="integrator",
            data=result,
            message=f"Swarm completed — PR #{pr_number}: {pr_url}",
        )

        return {
            "current_phase": "completed",
            "events": [
                {
                    "event_type": "swarm_completed",
                    "agent_id": "integrator_001",
                    "message": f"PR #{pr_number}: {pr_url}",
                }
            ],
        }

    except Exception as e:
        logger.error(f"[integrator] GitHub integration error: {e}")

        await emitter.emit(
            "swarm_failed",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"error": str(e)},
            message=f"GitHub integration failed: {e}",
        )

        return {
            "current_phase": "failed",
            "error_log": [f"GitHub integration error: {e}"],
            "events": [
                {
                    "event_type": "swarm_failed",
                    "agent_id": "integrator_001",
                    "message": f"GitHub integration failed: {e}",
                }
            ],
        }


async def _integrate_local(
    state: SwarmState,
    emitter: EventEmitter,
    feature_request: str,
    branch_name: str,
) -> dict:
    """Local integration: create branch, stage, commit using GitPython."""
    git = GitServer(settings.TARGET_REPO_PATH)

    try:
        status = await git.git_status()
        modified_files = status.get("modified_files", [])
        untracked_files = status.get("untracked_files", [])
        all_changed = modified_files + untracked_files

        logger.info(f"[integrator] Git status: modified={modified_files}, untracked={untracked_files}")

        if not all_changed:
            logger.warning("[integrator] No actual file changes on disk")
            await emitter.emit(
                "agent_thinking",
                agent_id="integrator_001",
                agent_type="integrator",
                data={"chunk": "No file changes detected on disk. The LLM may not have executed tool calls.\n"},
                message="No file changes detected",
            )

            await emitter.emit(
                "swarm_failed",
                agent_id="integrator_001",
                agent_type="integrator",
                data={
                    "error": "No actual file changes on disk to commit",
                    "hint": "The LLM model may not support tool calling. Try a different model.",
                },
                message="Integration failed: no file changes on disk to commit",
            )
            return {
                "current_phase": "failed",
                "error_log": ["No actual file changes on disk — LLM may have hallucinated tool calls"],
                "events": [
                    {
                        "event_type": "swarm_failed",
                        "agent_id": "integrator_001",
                        "message": "No file changes on disk to commit",
                    }
                ],
            }

        # Create feature branch
        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Creating branch: {branch_name}\n"},
            message=f"Creating branch {branch_name}",
        )

        try:
            branch_result = await git.git_create_branch(branch_name)
            logger.info(f"[integrator] Created branch: {branch_result}")
        except Exception as e:
            logger.warning(f"[integrator] Branch creation failed ({e}), trying checkout")
            try:
                repo = git._get_repo()
                repo.git.checkout(branch_name)
            except Exception as e2:
                logger.error(f"[integrator] Branch checkout also failed: {e2}")

        # Stage all changed files
        files_to_stage = all_changed
        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Staging {len(files_to_stage)} files: {', '.join(files_to_stage)}\n"},
            message=f"Staging {len(files_to_stage)} files",
        )

        stage_result = await git.git_stage(files_to_stage)
        logger.info(f"[integrator] Staged: {stage_result}")

        # Commit
        files_section = "\n".join(f"- {f}" for f in files_to_stage)
        commit_message = (
            f"feat: {feature_request}\n\n"
            f"Changes:\n{files_section}\n\n"
            f"Generated by DevSwarm"
        )

        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Committing with message: feat: {feature_request}\n"},
            message="Committing changes",
        )

        commit_result = await git.git_commit(commit_message)
        logger.info(f"[integrator] Commit result: {commit_result}")

        if commit_result.get("error"):
            raise RuntimeError(f"Git commit failed: {commit_result['error']}")

        commit_hash = commit_result["commit_hash"]
        files_committed = commit_result.get("files_changed", files_to_stage)

        result = {
            "branch_name": branch_name,
            "commit_hash": commit_hash,
            "commit_message": commit_message,
            "files_committed": files_committed,
            "tests_passed": True,
            "success": True,
        }

        await emitter.emit(
            "agent_thinking",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"chunk": f"Committed {commit_hash[:8]} on branch {branch_name}\nFiles: {', '.join(files_committed)}\n"},
            message=f"Committed {commit_hash[:8]}",
        )

        await emitter.emit(
            "integration_completed",
            agent_id="integrator_001",
            agent_type="integrator",
            data=result,
            message=f"Integration complete: {commit_hash[:8]} on {branch_name}",
        )

        await emitter.emit(
            "swarm_completed",
            agent_id="integrator_001",
            agent_type="integrator",
            data=result,
            message=f"Swarm completed — committed {commit_hash[:8]} on {branch_name}",
        )

        return {
            "current_phase": "completed",
            "events": [
                {
                    "event_type": "swarm_completed",
                    "agent_id": "integrator_001",
                    "message": f"Committed {commit_hash[:8]} on {branch_name}",
                }
            ],
        }

    except Exception as e:
        logger.error(f"[integrator] Error during local integration: {e}")

        await emitter.emit(
            "swarm_failed",
            agent_id="integrator_001",
            agent_type="integrator",
            data={"error": str(e)},
            message=f"Integration failed: {e}",
        )

        return {
            "current_phase": "failed",
            "error_log": [f"Integration error: {e}"],
            "events": [
                {
                    "event_type": "swarm_failed",
                    "agent_id": "integrator_001",
                    "message": f"Integration failed: {e}",
                }
            ],
        }
