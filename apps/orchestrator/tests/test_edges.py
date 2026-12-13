"""Routing decisions of the LangGraph: every branch of every edge function."""

from __future__ import annotations

import pytest

from graph.edges import (
    check_execution_complete,
    route_after_plan,
    route_human_decision,
    route_review_result,
    route_test_result,
)
from tests.conftest import make_plan


def verdict_event(verdict: str) -> dict:
    return {"message": f"Review verdict: {verdict}"}


class TestRouteAfterPlan:
    def test_goes_to_execution_with_a_plan(self, base_state):
        assert route_after_plan(base_state) == "execute_tasks"

    def test_fails_when_planning_failed(self, base_state):
        base_state["current_phase"] = "failed"
        assert route_after_plan(base_state) == "failed"

    def test_fails_without_a_plan(self, base_state):
        base_state["execution_plan"] = None
        assert route_after_plan(base_state) == "failed"


class TestCheckExecutionComplete:
    def test_keeps_executing_while_coder_groups_remain(self, base_state):
        assert check_execution_complete(base_state) == "execute_tasks"

    def test_moves_to_review_after_the_last_group(self, base_state):
        base_state["current_group_index"] = 2
        assert check_execution_complete(base_state) == "review_changes"

    def test_skips_groups_without_coder_tasks(self, base_state):
        base_state["execution_plan"] = make_plan(
            [["task_001"], ["task_002"]], agent_types={"task_002": "tester"}
        )
        base_state["current_group_index"] = 1
        assert check_execution_complete(base_state) == "review_changes"

    def test_fails_when_execution_failed(self, base_state):
        base_state["current_phase"] = "failed"
        assert check_execution_complete(base_state) == "failed"


class TestRouteReviewResult:
    def test_approve_goes_to_tests(self, base_state):
        base_state["events"] = [verdict_event("approve")]
        assert route_review_result(base_state) == "run_tests"

    def test_no_verdict_defaults_to_approve(self, base_state):
        assert route_review_result(base_state) == "run_tests"

    def test_needs_discussion_waits_for_a_human(self, base_state):
        base_state["events"] = [verdict_event("needs_discussion")]
        assert route_review_result(base_state) == "wait_for_human"

    def test_request_changes_re_executes_while_replans_remain(self, base_state):
        base_state["events"] = [verdict_event("request_changes")]
        assert route_review_result(base_state) == "execute_tasks"

    def test_request_changes_stops_after_two_replans(self, base_state):
        base_state["events"] = [verdict_event("request_changes")]
        base_state["replan_count"] = 2
        assert route_review_result(base_state) == "run_tests"

    def test_uses_the_latest_verdict(self, base_state):
        base_state["events"] = [
            verdict_event("request_changes"),
            {"message": "unrelated event"},
            verdict_event("approve"),
        ]
        assert route_review_result(base_state) == "run_tests"


class TestRouteTestResult:
    def test_passing_tests_integrate(self, base_state):
        base_state["test_results"] = [{"all_passing": True}]
        assert route_test_result(base_state) == "integrate"

    def test_no_test_results_integrates(self, base_state):
        assert route_test_result(base_state) == "integrate"

    def test_failing_tests_retry_while_allowed(self, base_state):
        base_state["test_results"] = [{"all_passing": True}, {"all_passing": False}]
        assert route_test_result(base_state) == "execute_tasks"

    @pytest.mark.parametrize("replan_count, group_index", [(2, 0), (0, 2)])
    def test_failing_tests_integrate_when_retries_run_out(self, base_state, replan_count, group_index):
        base_state["test_results"] = [{"all_passing": False}]
        base_state["replan_count"] = replan_count
        base_state["current_group_index"] = group_index
        assert route_test_result(base_state) == "integrate"


class TestRouteHumanDecision:
    def test_approved_continues_to_tests(self, base_state):
        base_state["human_approval_response"] = "approved"
        assert route_human_decision(base_state) == "run_tests"

    @pytest.mark.parametrize("response", ["rejected", None, "maybe"])
    def test_anything_else_fails(self, base_state, response):
        base_state["human_approval_response"] = response
        assert route_human_decision(base_state) == "failed"
