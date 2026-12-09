"""Run real agents end to end against a scripted fake LLM (no network, no API key)."""

from __future__ import annotations

import json

import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel

import agents.base_agent as base_agent
from agents.planner import PlannerAgent
from agents.reviewer import ReviewerAgent
from tests.conftest import make_subtask


class RecordingEmitter:
    def __init__(self) -> None:
        self.events: list[dict] = []

    async def emit(self, event_type: str, **kwargs) -> None:
        self.events.append({"event_type": event_type, **kwargs})

    def types(self) -> list[str]:
        return [e["event_type"] for e in self.events]


@pytest.fixture
def scripted_llm(monkeypatch):
    """Make every agent use a fake LLM that returns the given responses in order."""

    def install(*responses: str) -> None:
        monkeypatch.setattr(base_agent, "create_llm", lambda: FakeListChatModel(responses=list(responses)))

    return install


async def test_planner_turns_llm_json_into_a_plan(scripted_llm):
    plan_json = {
        "analysis": "Only the header stylesheet changes",
        "subtasks": [
            {
                "id": "task_001",
                "title": "Recolour header",
                "description": "Set background to crimson in src/Header.css",
                "agent_type": "coder",
                "files_to_modify": ["src/Header.css"],
            }
        ],
        "parallel_groups": [["task_001"]],
        "estimated_duration_seconds": 45,
    }
    scripted_llm(f"Here is the plan:\n```json\n{json.dumps(plan_json)}\n```")
    emitter = RecordingEmitter()
    agent = PlannerAgent("planner-1", "planner", [], emitter)

    result = await agent.run(context={"feature_request": "Make the header crimson"})

    plan = result["execution_plan"]
    assert [st.id for st in plan.dag.subtasks] == ["task_001"]
    assert plan.dag.subtasks[0].files_to_modify == ["src/Header.css"]
    types = emitter.types()
    assert types[0] == "planning_started"
    assert types[-1] == "planning_completed"
    assert "task_failed" not in types


async def test_planner_failure_is_reported_not_raised(scripted_llm):
    scripted_llm("Sorry, I cannot produce a plan.")
    emitter = RecordingEmitter()
    agent = PlannerAgent("planner-1", "planner", [], emitter)

    result = await agent.run(context={"feature_request": "x"})

    assert result["success"] is False
    assert result["error_type"] == "ValueError"
    assert emitter.types()[-1] == "task_failed"


@pytest.mark.parametrize(
    "verdict, expected_event",
    [
        ("approve", "task_completed"),
        ("request_changes", "review_requested"),
        ("needs_discussion", "human_approval_needed"),
    ],
)
async def test_reviewer_emits_the_event_for_each_verdict(scripted_llm, verdict, expected_event):
    scripted_llm(json.dumps({"verdict": verdict, "summary": "checked", "comments": []}))
    emitter = RecordingEmitter()
    agent = ReviewerAgent("reviewer-1", "reviewer", [], emitter)

    result = await agent.run(
        make_subtask("review_001", agent_type="reviewer"),
        {"feature_request": "x", "code_changes": [{"file_path": "a.css", "diff": "+color: red"}]},
    )

    assert result["verdict"] == verdict
    assert emitter.types()[-1] == expected_event


async def test_event_emitter_failures_never_crash_an_agent(scripted_llm):
    class BrokenEmitter:
        async def emit(self, *args, **kwargs):
            raise RuntimeError("socket closed")

    scripted_llm(json.dumps({"verdict": "approve", "summary": "ok"}))
    agent = ReviewerAgent("reviewer-1", "reviewer", [], BrokenEmitter())
    result = await agent.run(make_subtask("r", agent_type="reviewer"), {})
    assert result["verdict"] == "approve"
