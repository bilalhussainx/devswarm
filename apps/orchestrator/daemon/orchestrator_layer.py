"""Orchestrator Layer — routes triaged events to approval queue or auto-fix.

Manages daily fix limits per repo and connects to the existing LangGraph
swarm pipeline for code agent dispatch.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from db.engine import async_session
from db import crud as existing_crud
from daemon import crud as daemon_crud


class OrchestratorLayer:
    """Routes triaged daemon events through approval or auto-fix."""

    def __init__(self, event_emitter, sio) -> None:
        self._emitter = event_emitter
        self._sio = sio

    async def route_event(
        self, repo, event_row, triage_result
    ) -> None:
        """Route a triaged event based on the triage decision.

        Args:
            repo: Repository SQLAlchemy model instance
            event_row: RepoEvent model instance
            triage_result: TriageResult from the triage agent
        """
        decision = triage_result.decision

        if decision == "skip":
            async with async_session() as db:
                await daemon_crud.update_event_status(db, event_row.id, "skipped")
            return

        if decision == "too_complex":
            async with async_session() as db:
                await daemon_crud.update_event_status(
                    db, event_row.id, "too_complex"
                )
            await self._emit_daemon_event(
                "daemon_event",
                f"Too complex for auto-fix: {event_row.title}",
                {
                    "event_id": event_row.id,
                    "repo_id": repo.id,
                    "repo_name": repo.full_name,
                    "decision": "too_complex",
                },
            )
            return

        # Check daily fix limit
        async with async_session() as db:
            fixes_today = await daemon_crud.count_fixes_today(db, repo.id)

        if fixes_today >= repo.max_fixes_per_day:
            async with async_session() as db:
                await daemon_crud.update_event_status(
                    db, event_row.id, "rate_limited"
                )
            await self._emit_daemon_event(
                "daemon_event",
                f"Rate limited ({fixes_today}/{repo.max_fixes_per_day} today): {event_row.title}",
                {
                    "event_id": event_row.id,
                    "repo_id": repo.id,
                    "repo_name": repo.full_name,
                    "decision": "rate_limited",
                },
            )
            return

        if decision == "auto_fix" and repo.auto_approve:
            # Auto-approve: dispatch to swarm immediately
            await self._dispatch_to_swarm(repo, event_row, triage_result)
        else:
            # Needs human approval
            async with async_session() as db:
                await daemon_crud.update_event_status(
                    db, event_row.id, "pending_approval"
                )
            await self._emit_daemon_event(
                "daemon_approval_needed",
                f"Approval needed: {event_row.title}",
                {
                    "event_id": event_row.id,
                    "repo_id": repo.id,
                    "repo_name": repo.full_name,
                    "source": event_row.source,
                    "title": event_row.title,
                    "external_url": event_row.external_url,
                    "decision": triage_result.decision,
                    "confidence": triage_result.confidence,
                    "reasoning": triage_result.reasoning,
                    "category": triage_result.category,
                    "estimated_size": triage_result.estimated_size,
                },
            )

    async def approve_event(self, event_id: str) -> dict:
        """User approves a pending event — dispatch to swarm."""
        async with async_session() as db:
            event = await daemon_crud.get_event_by_id(db, event_id)
            if not event or event.status != "pending_approval":
                return {"error": "Event not found or not pending approval"}

            repo = await existing_crud.get_repository_by_id(db, event.repository_id)
            if not repo:
                return {"error": "Repository not found"}

            triage = await daemon_crud.get_triage_for_event(db, event_id)

        await self._dispatch_to_swarm(repo, event, triage)
        return {"status": "dispatched", "event_id": event_id}

    async def reject_event(self, event_id: str) -> dict:
        """User rejects a pending event."""
        async with async_session() as db:
            event = await daemon_crud.get_event_by_id(db, event_id)
            if not event or event.status != "pending_approval":
                return {"error": "Event not found or not pending approval"}

            await daemon_crud.update_event_status(db, event_id, "rejected")

        await self._emit_daemon_event(
            "daemon_event",
            f"Rejected: {event.title}",
            {"event_id": event_id, "decision": "rejected"},
        )
        return {"status": "rejected", "event_id": event_id}

    async def _dispatch_to_swarm(self, repo, event, triage_result) -> None:
        """Create an AgentTask and trigger the existing LangGraph swarm."""
        async with async_session() as db:
            # Get user's GitHub token
            token = await existing_crud.get_github_token_for_user(
                db, repo.user_id
            )
            if not token:
                await daemon_crud.update_event_status(
                    db, event.id, "failed"
                )
                return

            # Build feature request text from event
            feature_request = self._build_feature_request(event, triage_result)

            # Create AgentTask in DB
            task = await existing_crud.create_agent_task(
                db,
                user_id=repo.user_id,
                feature_request=feature_request,
                mode="github",
                repository_id=repo.id,
            )

            # Link event to task
            await daemon_crud.link_event_to_task(db, event.id, task.id)
            await daemon_crud.update_event_status(db, event.id, "processing")

        # Build initial state matching main.py start_swarm format (lines 159-178)
        session_ctx = {
            "mode": "github",
            "github_token": token,
            "github_owner": repo.owner,
            "github_repo": repo.name,
            "github_branch": repo.default_branch,
            "user_id": repo.user_id,
            "task_db_id": task.id,
        }

        initial_state = {
            "feature_request": feature_request,
            "target_repo_path": "",
            "session_context": session_ctx,
            "execution_plan": None,
            "codebase_analysis": None,
            "active_tasks": [],
            "completed_tasks": [],
            "failed_tasks": [],
            "code_changes": [],
            "test_results": [],
            "review_comments": [],
            "needs_human_approval": False,
            "human_approval_response": None,
            "replan_count": 0,
            "current_group_index": 0,
            "current_phase": "planning",
            "events": [],
            "error_log": [],
        }

        # Import swarm_graph from main (lazy to avoid circular import)
        from main import swarm_graph, event_emitter

        event_emitter.set_task_db_id(task.id)

        # Run swarm in background task
        asyncio.create_task(
            self._run_swarm_for_event(
                initial_state, event.id, task.id, repo.full_name
            )
        )

        await self._emit_daemon_event(
            "daemon_event",
            f"Dispatched to swarm: {event.title}",
            {
                "event_id": event.id,
                "task_id": task.id,
                "repo_name": repo.full_name,
                "decision": "dispatched",
            },
        )

    async def _run_swarm_for_event(
        self,
        initial_state: dict,
        event_id: str,
        task_id: str,
        repo_name: str,
    ) -> None:
        """Execute the LangGraph swarm and update event status on completion."""
        from main import swarm_graph, event_emitter

        try:
            final_state = await swarm_graph.ainvoke(initial_state)
            phase = final_state.get("current_phase", "unknown")

            status = "completed" if phase == "completed" else "failed"
            async with async_session() as db:
                await daemon_crud.update_event_status(db, event_id, status)

            await event_emitter.emit(
                "swarm_completed" if phase == "completed" else "swarm_failed",
                agent_id="daemon-orchestrator",
                agent_type="orchestrator",
                data={
                    "event_id": event_id,
                    "final_phase": phase,
                    "completed_tasks": final_state.get("completed_tasks", []),
                    "failed_tasks": final_state.get("failed_tasks", []),
                },
                message=f"Daemon swarm finished ({phase}) for {repo_name}",
            )
        except asyncio.CancelledError:
            async with async_session() as db:
                await daemon_crud.update_event_status(db, event_id, "failed")
        except Exception as e:
            async with async_session() as db:
                await daemon_crud.update_event_status(db, event_id, "failed")
            print(f"[daemon-orchestrator] Swarm error for event {event_id}: {e}")

    def _build_feature_request(self, event, triage_result) -> str:
        """Build a feature_request string for the LangGraph swarm from event data."""
        payload = event.payload or {}

        if event.source == "ci":
            return (
                f"Fix CI failure: {event.title}\n\n"
                f"Workflow: {payload.get('workflow_name', 'unknown')}\n"
                f"Branch: {payload.get('branch', 'unknown')}\n"
                f"Commit: {payload.get('commit_sha', 'unknown')[:10]}\n\n"
                f"Error logs:\n{payload.get('log_excerpt', 'No logs available')}\n\n"
                f"Triage assessment: {triage_result.reasoning if triage_result else ''}\n"
                f"Estimated size: {triage_result.estimated_size if triage_result else 'unknown'}"
            )

        if event.source == "issue":
            return (
                f"Fix GitHub issue: {event.title}\n\n"
                f"Issue body:\n{payload.get('body', 'No description')}\n\n"
                f"Labels: {', '.join(payload.get('labels', []))}\n\n"
                f"Triage assessment: {triage_result.reasoning if triage_result else ''}\n"
                f"Estimated size: {triage_result.estimated_size if triage_result else 'unknown'}"
            )

        if event.source == "pr":
            return (
                f"Fix issue with PR: {event.title}\n\n"
                f"PR body:\n{payload.get('body', 'No description')}\n\n"
                f"Failed checks: {', '.join(payload.get('failed_checks', []))}\n\n"
                f"Triage assessment: {triage_result.reasoning if triage_result else ''}\n"
                f"Estimated size: {triage_result.estimated_size if triage_result else 'unknown'}"
            )

        # Generic fallback
        return (
            f"{event.title}\n\n"
            f"Details: {str(payload)[:2000]}\n\n"
            f"Triage: {triage_result.reasoning if triage_result else ''}"
        )

    async def _emit_daemon_event(
        self, event_type: str, message: str, data: dict | None = None
    ) -> None:
        """Broadcast daemon events to all connected clients via Socket.IO."""
        await self._sio.emit(
            "swarm_event",
            {
                "event_type": event_type,
                "agent_id": "daemon",
                "agent_type": "daemon",
                "task_id": None,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "data": data or {},
                "message": message,
            },
        )
