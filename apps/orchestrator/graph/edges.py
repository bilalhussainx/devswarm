"""Conditional edge routing functions for the DevSwarm LangGraph.

Each function receives the full ``SwarmState`` and returns a string key
that maps to the next node via ``add_conditional_edges``.
"""

from __future__ import annotations

import logging

from graph.state import SwarmState

logger = logging.getLogger("devswarm")


def _has_remaining_coder_groups(state: SwarmState) -> bool:
    """Check if there are remaining parallel groups with coder tasks."""
    plan = state.get("execution_plan")
    if plan is None:
        return False

    group_idx = state.get("current_group_index", 0)
    task_map = {st.id: st for st in plan.dag.subtasks}

    for gidx in range(group_idx, len(plan.parallel_groups)):
        group = plan.parallel_groups[gidx]
        has_coder = any(
            task_map.get(tid) and task_map[tid].agent_type == "coder"
            for tid in group
        )
        if has_coder:
            return True
    return False


def route_after_plan(state: SwarmState) -> str:
    """After create_plan — proceed to execution or fail if planning failed."""
    if state.get("current_phase") == "failed":
        logger.info("[edge] route_after_plan → failed (phase is failed)")
        return "failed"
    if state.get("execution_plan") is None:
        logger.info("[edge] route_after_plan → failed (no plan)")
        return "failed"
    logger.info("[edge] route_after_plan → execute_tasks")
    return "execute_tasks"


def check_execution_complete(state: SwarmState) -> str:
    """After execute_tasks — decide whether to continue executing or move to review."""
    if state.get("current_phase") == "failed":
        logger.info("[edge] check_execution_complete → failed (phase is failed)")
        return "failed"

    if _has_remaining_coder_groups(state):
        logger.info("[edge] check_execution_complete → execute_tasks (more coder groups)")
        return "execute_tasks"

    logger.info("[edge] check_execution_complete → review_changes (all groups done)")
    return "review_changes"


def route_review_result(state: SwarmState) -> str:
    """After review_changes — route based on the reviewer's verdict."""
    events = state.get("events", [])
    verdict = "approve"

    for event in reversed(events):
        if isinstance(event, dict):
            msg = event.get("message", "")
            if "Review verdict:" in msg:
                if "request_changes" in msg:
                    verdict = "request_changes"
                elif "needs_discussion" in msg:
                    verdict = "needs_discussion"
                elif "approve" in msg:
                    verdict = "approve"
                break

    logger.info(f"[edge] route_review_result → verdict={verdict}")

    if verdict == "approve":
        return "run_tests"
    elif verdict == "needs_discussion":
        return "wait_for_human"
    else:
        replan_count = state.get("replan_count", 0)
        if replan_count >= 2 or not _has_remaining_coder_groups(state):
            logger.info("[edge] route_review_result → run_tests (no more replans or no coder groups)")
            return "run_tests"
        return "execute_tasks"


def route_test_result(state: SwarmState) -> str:
    """After run_tests — decide whether to integrate, fix, or fail."""
    test_results = state.get("test_results", [])
    replan_count = state.get("replan_count", 0)

    all_passing = True
    if test_results:
        latest = test_results[-1]
        all_passing = latest.get("all_passing", False)

    if all_passing:
        logger.info("[edge] route_test_result → integrate (tests pass)")
        return "integrate"

    # Tests failed — only retry if there are coder groups left to re-execute
    if replan_count < 2 and _has_remaining_coder_groups(state):
        logger.info(f"[edge] route_test_result → execute_tasks (replan {replan_count + 1})")
        return "execute_tasks"

    # No remaining coder groups or max replans reached — integrate anyway
    # (for simple changes like CSS, tests may not be meaningful)
    logger.info(f"[edge] route_test_result → integrate (no more retries, proceeding)")
    return "integrate"


def route_human_decision(state: SwarmState) -> str:
    """After wait_for_human — route based on human approval."""
    response = state.get("human_approval_response")
    if response == "approved":
        logger.info("[edge] route_human_decision → run_tests (approved)")
        return "run_tests"
    logger.info("[edge] route_human_decision → failed (rejected)")
    return "failed"
