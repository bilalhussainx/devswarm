"""DevSwarm Daemon — background polling process that watches GitHub repos.

Runs as an asyncio.Task inside the FastAPI process. Started/stopped via API.
Polls GitHub for CI failures, new issues, and stale PRs, then routes them
through triage and the orchestrator layer.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from agents.triage import TriageAgent
from daemon import crud as daemon_crud
from daemon.github_poller import GitHubPoller
from daemon.orchestrator_layer import OrchestratorLayer
from db import crud as existing_crud
from db.engine import async_session


class Daemon:
    """Background daemon that polls watched repositories for events."""

    def __init__(self, event_emitter, sio) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._triage = TriageAgent()
        self._orchestrator = OrchestratorLayer(event_emitter, sio)
        self._emitter = event_emitter
        self._sio = sio

    @property
    def is_running(self) -> bool:
        return (
            self._running
            and self._task is not None
            and not self._task.done()
        )

    @property
    def orchestrator(self) -> OrchestratorLayer:
        return self._orchestrator

    async def start(self) -> bool:
        """Start the daemon polling loop. Returns False if already running."""
        if self.is_running:
            return False

        self._running = True
        self._task = asyncio.create_task(self._poll_loop())

        async with async_session() as db:
            await daemon_crud.update_daemon_state(
                db,
                is_running=True,
                started_at=datetime.now(timezone.utc),
                error_message=None,
            )

        await self._emit_daemon_event(
            "daemon_started", "Daemon polling started"
        )
        print("[daemon] Started polling loop")
        return True

    async def stop(self) -> bool:
        """Stop the daemon polling loop. Returns False if not running."""
        if not self.is_running:
            return False

        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        async with async_session() as db:
            await daemon_crud.update_daemon_state(db, is_running=False)

        await self._emit_daemon_event(
            "daemon_stopped", "Daemon polling stopped"
        )
        print("[daemon] Stopped polling loop")
        return True

    async def get_status(self) -> dict:
        """Return current daemon status."""
        async with async_session() as db:
            return await daemon_crud.get_daemon_state(db)

    # ── Internal poll loop ────────────────────────────────────────────────

    async def _poll_loop(self) -> None:
        """Main loop: iterate over watched repos, poll, triage, route."""
        while self._running:
            try:
                async with async_session() as db:
                    repos = await daemon_crud.get_watched_repositories(db)

                if not repos:
                    # No repos to watch — sleep and retry
                    await asyncio.sleep(60)
                    continue

                for repo in repos:
                    if not self._running:
                        break
                    try:
                        await self._poll_repo(repo)
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        print(
                            f"[daemon] Error polling {repo.full_name}: {e}"
                        )

                # Update daemon heartbeat
                async with async_session() as db:
                    await daemon_crud.update_daemon_state(
                        db,
                        last_poll_at=datetime.now(timezone.utc),
                        repos_watched=len(repos),
                    )

                # Sleep for the minimum interval across all repos
                min_interval = min(
                    (r.polling_interval_seconds for r in repos),
                    default=300,
                )
                await asyncio.sleep(max(min_interval, 30))  # At least 30s

            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(f"[daemon] Poll loop error: {e}")
                async with async_session() as db:
                    await daemon_crud.update_daemon_state(
                        db, error_message=str(e)
                    )
                await asyncio.sleep(60)  # Back off on error

    async def _poll_repo(self, repo) -> None:
        """Poll a single repo for new events, triage each, and route."""
        async with async_session() as db:
            token = await existing_crud.get_github_token_for_user(
                db, repo.user_id
            )
        if not token:
            return

        poller = GitHubPoller(token, repo.owner, repo.name)

        # Collect events from enabled watchers
        new_events: list[dict] = []

        if repo.watch_ci:
            try:
                ci_events = await poller.get_failed_ci_runs(
                    since=repo.last_polled_at
                )
                new_events.extend(ci_events)
            except Exception as e:
                print(f"[daemon] CI watch error for {repo.full_name}: {e}")

        if repo.watch_issues:
            try:
                labels = repo.trigger_labels or ["devswarm"]
                issue_events = await poller.get_labeled_issues(
                    labels, since=repo.last_polled_at
                )
                new_events.extend(issue_events)
            except Exception as e:
                print(
                    f"[daemon] Issue watch error for {repo.full_name}: {e}"
                )

        if repo.watch_prs:
            try:
                pr_events = await poller.get_stale_prs()
                new_events.extend(pr_events)
                failing_events = await poller.get_failing_pr_checks()
                new_events.extend(failing_events)
            except Exception as e:
                print(f"[daemon] PR watch error for {repo.full_name}: {e}")

        # Process each event sequentially per repo to avoid conflicts
        for event_data in new_events:
            try:
                await self._process_event(repo, event_data)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                print(
                    f"[daemon] Error processing event for {repo.full_name}: {e}"
                )

        # Update last polled timestamp
        async with async_session() as db:
            r = await existing_crud.get_repository_by_id(db, repo.id)
            if r:
                r.last_polled_at = datetime.now(timezone.utc)
                await db.commit()

    async def _process_event(self, repo, event_data: dict) -> None:
        """Deduplicate, triage, and route a single event."""
        external_id = event_data.get("external_id")

        # 1. Dedup: check if we've already seen this event
        if external_id:
            async with async_session() as db:
                existing = await daemon_crud.get_event_by_external_id(
                    db,
                    repo.id,
                    event_data["source"],
                    external_id,
                )
                if existing:
                    return

        # 2. Create RepoEvent row
        async with async_session() as db:
            event_row = await daemon_crud.create_repo_event(
                db,
                repository_id=repo.id,
                source=event_data["source"],
                event_type=event_data["event_type"],
                title=event_data["title"],
                external_id=external_id,
                external_url=event_data.get("external_url"),
                payload=event_data.get("payload"),
            )

        # 3. Triage with 7B model
        summary = self._triage.build_event_summary(event_data, repo.full_name)
        triage_result, latency_ms = await self._triage.triage(summary)

        async with async_session() as db:
            await daemon_crud.create_triage_decision(
                db,
                event_id=event_row.id,
                decision=triage_result.decision,
                confidence=triage_result.confidence,
                reasoning=triage_result.reasoning,
                category=triage_result.category,
                estimated_size=triage_result.estimated_size,
                model_used=self._triage.model_name,
                latency_ms=latency_ms,
            )
            await daemon_crud.update_event_status(
                db, event_row.id, "triaged"
            )

        # 4. Emit event to frontend
        await self._emit_daemon_event(
            "daemon_event",
            f"New {event_data['source']} event: {event_data['title']}",
            {
                "event_id": event_row.id,
                "repo_id": repo.id,
                "repo_name": repo.full_name,
                "source": event_data["source"],
                "event_type": event_data["event_type"],
                "title": event_data["title"],
                "external_url": event_data.get("external_url"),
                "triage_decision": triage_result.decision,
                "triage_confidence": triage_result.confidence,
                "triage_reasoning": triage_result.reasoning,
                "triage_category": triage_result.category,
            },
        )

        # 5. Route through orchestrator layer
        await self._orchestrator.route_event(repo, event_row, triage_result)

    # ── Socket.IO helpers ─────────────────────────────────────────────────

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
