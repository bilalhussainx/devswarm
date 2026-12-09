from __future__ import annotations

import asyncio

from graph.swarm_graph import build_swarm_graph


class NullEmitter:
    async def emit(self, *args, **kwargs) -> None:
        return None


def test_graph_compiles_with_every_node_and_route():
    graph = build_swarm_graph(NullEmitter(), asyncio.Event())
    nodes = set(graph.get_graph().nodes)
    assert {
        "analyze_codebase",
        "create_plan",
        "execute_tasks",
        "review_changes",
        "wait_for_human",
        "run_tests",
        "integrate",
        "failed",
    } <= nodes


def test_graph_starts_at_codebase_analysis():
    graph = build_swarm_graph(NullEmitter(), asyncio.Event()).get_graph()
    starts = [e.target for e in graph.edges if e.source == "__start__"]
    assert starts == ["analyze_codebase"]
