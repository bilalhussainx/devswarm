"""Main LangGraph state graph definition for DevSwarm.

Compiles the full orchestration pipeline:

    START
     → analyze_codebase
     → create_plan
         ├─ success → execute_tasks
         └─ failure → failed → END
     → execute_tasks  ←─── (loop back for more groups / fix tasks)
         ├─ more groups  → execute_tasks
         ├─ all done     → review_changes
         └─ critical fail → failed → END
     → review_changes
         ├─ approve      → run_tests
         ├─ request_changes → execute_tasks
         └─ needs_discussion → wait_for_human
     → wait_for_human
         ├─ approved → run_tests
         └─ rejected → failed → END
     → run_tests
         ├─ passing       → integrate
         ├─ failing (retry) → execute_tasks
         └─ failing (max)  → failed → END
     → integrate
     → END
"""

from __future__ import annotations

import asyncio

from langgraph.graph import END, StateGraph

from agents.event_emitter import EventEmitter
from graph.edges import (
    check_execution_complete,
    route_after_plan,
    route_human_decision,
    route_review_result,
    route_test_result,
)
from graph.nodes import (
    analyze_codebase_node,
    configure_nodes,
    create_plan_node,
    execute_tasks_node,
    integrate_node,
    review_changes_node,
    run_tests_node,
    wait_for_human_node,
)
from graph.state import SwarmState


def _make_failed_node():
    """Terminal node that marks the swarm as failed."""

    async def failed_node(state: SwarmState) -> dict:
        return {
            "current_phase": "failed",
            "events": [
                {
                    "event_type": "swarm_failed",
                    "agent_id": "orchestrator",
                    "message": "Swarm failed after exhausting retries",
                }
            ],
        }

    return failed_node


def build_swarm_graph(
    event_emitter: EventEmitter,
    human_approval_event: asyncio.Event,
) -> StateGraph:
    """Wire up the full state graph and return the compiled runnable.

    Parameters
    ----------
    event_emitter:
        Shared EventEmitter that all agents use to broadcast to the frontend.
    human_approval_event:
        An ``asyncio.Event`` that ``wait_for_human_node`` blocks on until the
        Socket.IO handler signals a human response.
    """
    configure_nodes(event_emitter, human_approval_event)

    # ── Build the graph ─────────────────────────────────────────────────
    graph = StateGraph(SwarmState)

    # Nodes
    graph.add_node("analyze_codebase", analyze_codebase_node)
    graph.add_node("create_plan", create_plan_node)
    graph.add_node("execute_tasks", execute_tasks_node)
    graph.add_node("review_changes", review_changes_node)
    graph.add_node("wait_for_human", wait_for_human_node)
    graph.add_node("run_tests", run_tests_node)
    graph.add_node("integrate", integrate_node)
    graph.add_node("failed", _make_failed_node())

    # ── Edges ───────────────────────────────────────────────────────────

    # Linear start
    graph.set_entry_point("analyze_codebase")
    graph.add_edge("analyze_codebase", "create_plan")

    # After planning — proceed or fail
    graph.add_conditional_edges(
        "create_plan",
        route_after_plan,
        {
            "execute_tasks": "execute_tasks",
            "failed": "failed",
        },
    )

    # After executing a parallel group — loop, advance, or fail
    graph.add_conditional_edges(
        "execute_tasks",
        check_execution_complete,
        {
            "execute_tasks": "execute_tasks",
            "review_changes": "review_changes",
            "failed": "failed",
        },
    )

    # After review — route based on verdict
    graph.add_conditional_edges(
        "review_changes",
        route_review_result,
        {
            "run_tests": "run_tests",
            "execute_tasks": "execute_tasks",
            "wait_for_human": "wait_for_human",
        },
    )

    # After human decision
    graph.add_conditional_edges(
        "wait_for_human",
        route_human_decision,
        {
            "run_tests": "run_tests",
            "failed": "failed",
        },
    )

    # After tests
    graph.add_conditional_edges(
        "run_tests",
        route_test_result,
        {
            "integrate": "integrate",
            "execute_tasks": "execute_tasks",
            "failed": "failed",
        },
    )

    # Terminal nodes
    graph.add_edge("integrate", END)
    graph.add_edge("failed", END)

    return graph.compile()
