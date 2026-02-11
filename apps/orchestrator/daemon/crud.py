"""Async CRUD operations for daemon-specific models.

Handles RepoEvent, TriageDecision, and DaemonState tables.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db.models import (
    AgentTask,
    DaemonState,
    RepoEvent,
    Repository,
    TriageDecision,
)


# ── Watched Repositories ─────────────────────────────────────────────────────


async def get_watched_repositories(db: AsyncSession) -> list[Repository]:
    """Get all repos that have any watch flag enabled."""
    result = await db.execute(
        select(Repository).where(
            (Repository.watch_ci == True)  # noqa: E712
            | (Repository.watch_issues == True)  # noqa: E712
            | (Repository.watch_prs == True)  # noqa: E712
        )
    )
    return list(result.scalars().all())


# ── RepoEvent ────────────────────────────────────────────────────────────────


async def create_repo_event(
    db: AsyncSession,
    repository_id: str,
    source: str,
    event_type: str,
    title: str,
    external_id: str | None = None,
    external_url: str | None = None,
    payload: dict | None = None,
) -> RepoEvent:
    event = RepoEvent(
        repository_id=repository_id,
        source=source,
        event_type=event_type,
        title=title,
        external_id=external_id,
        external_url=external_url,
        payload=payload,
        status="new",
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


async def get_event_by_external_id(
    db: AsyncSession, repo_id: str, source: str, external_id: str
) -> RepoEvent | None:
    """Check if an event with this external_id already exists (dedup)."""
    result = await db.execute(
        select(RepoEvent).where(
            RepoEvent.repository_id == repo_id,
            RepoEvent.source == source,
            RepoEvent.external_id == external_id,
        )
    )
    return result.scalar_one_or_none()


async def get_event_by_id(db: AsyncSession, event_id: str) -> RepoEvent | None:
    return await db.get(RepoEvent, event_id)


async def update_event_status(
    db: AsyncSession, event_id: str, status: str
) -> None:
    event = await db.get(RepoEvent, event_id)
    if event:
        event.status = status
        await db.commit()


async def get_events_for_repo(
    db: AsyncSession,
    repo_id: str,
    status: str | None = None,
    limit: int = 50,
) -> list[RepoEvent]:
    query = select(RepoEvent).where(RepoEvent.repository_id == repo_id)
    if status:
        query = query.where(RepoEvent.status == status)
    query = query.order_by(RepoEvent.created_at.desc()).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_all_events(
    db: AsyncSession,
    status: str | None = None,
    limit: int = 50,
) -> list[RepoEvent]:
    query = select(RepoEvent)
    if status:
        query = query.where(RepoEvent.status == status)
    query = query.order_by(RepoEvent.created_at.desc()).limit(limit)
    result = await db.execute(query)
    return list(result.scalars().all())


async def get_pending_approvals(
    db: AsyncSession, limit: int = 50
) -> list[RepoEvent]:
    """Get events waiting for human approval."""
    result = await db.execute(
        select(RepoEvent)
        .where(RepoEvent.status == "pending_approval")
        .order_by(RepoEvent.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def link_event_to_task(
    db: AsyncSession, event_id: str, task_id: str
) -> None:
    task = await db.get(AgentTask, task_id)
    if task:
        task.source_event_id = event_id
        await db.commit()


# ── TriageDecision ───────────────────────────────────────────────────────────


async def create_triage_decision(
    db: AsyncSession,
    event_id: str,
    decision: str,
    confidence: float,
    reasoning: str,
    category: str | None,
    estimated_size: str,
    model_used: str,
    latency_ms: int,
) -> TriageDecision:
    td = TriageDecision(
        event_id=event_id,
        decision=decision,
        confidence=confidence,
        reasoning=reasoning,
        category=category,
        estimated_size=estimated_size,
        model_used=model_used,
        latency_ms=latency_ms,
    )
    db.add(td)
    await db.commit()
    await db.refresh(td)
    return td


async def get_triage_for_event(
    db: AsyncSession, event_id: str
) -> TriageDecision | None:
    result = await db.execute(
        select(TriageDecision).where(TriageDecision.event_id == event_id)
    )
    return result.scalar_one_or_none()


# ── Fix count (rate limiting) ────────────────────────────────────────────────


async def count_fixes_today(db: AsyncSession, repo_id: str) -> int:
    """Count events processed or completed today for rate limiting."""
    today_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    result = await db.execute(
        select(func.count(RepoEvent.id)).where(
            RepoEvent.repository_id == repo_id,
            RepoEvent.status.in_(["processing", "completed"]),
            RepoEvent.created_at >= today_start,
        )
    )
    return result.scalar_one() or 0


# ── DaemonState ──────────────────────────────────────────────────────────────


async def update_daemon_state(
    db: AsyncSession,
    is_running: bool | None = None,
    started_at: datetime | None = None,
    last_poll_at: datetime | None = None,
    repos_watched: int | None = None,
    total_events_today: int | None = None,
    error_message: str | None = None,
) -> None:
    """Upsert the singleton daemon state row."""
    state = await db.get(DaemonState, 1)
    if not state:
        state = DaemonState(id=1)
        db.add(state)

    if is_running is not None:
        state.is_running = is_running
    if started_at is not None:
        state.started_at = started_at
    if last_poll_at is not None:
        state.last_poll_at = last_poll_at
    if repos_watched is not None:
        state.repos_watched = repos_watched
    if total_events_today is not None:
        state.total_events_today = total_events_today
    if error_message is not None:
        state.error_message = error_message

    await db.commit()


async def get_daemon_state(db: AsyncSession) -> dict:
    """Return daemon state as a plain dict."""
    state = await db.get(DaemonState, 1)
    if not state:
        return {
            "is_running": False,
            "started_at": None,
            "last_poll_at": None,
            "repos_watched": 0,
            "total_events_today": 0,
            "error_message": None,
        }
    return {
        "is_running": state.is_running,
        "started_at": state.started_at.isoformat() if state.started_at else None,
        "last_poll_at": state.last_poll_at.isoformat() if state.last_poll_at else None,
        "repos_watched": state.repos_watched,
        "total_events_today": state.total_events_today,
        "error_message": state.error_message,
    }
