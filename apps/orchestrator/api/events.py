"""REST API routes for daemon-detected repo events."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from api.auth import get_current_user
from daemon import crud as daemon_crud
from db.engine import async_session
from db.models import User

router = APIRouter(prefix="/api/events", tags=["events"])


class EventResponse(BaseModel):
    id: str
    repository_id: str
    source: str
    event_type: str
    title: str
    external_url: str | None
    status: str
    triage_decision: str | None
    triage_confidence: float | None
    triage_reasoning: str | None
    triage_category: str | None
    triage_estimated_size: str | None
    created_at: str


@router.get("", response_model=list[EventResponse])
async def list_events(
    repository_id: str | None = None,
    status: str | None = None,
    limit: int = Query(50, le=200),
    user: User = Depends(get_current_user),
):
    """List daemon-detected events, optionally filtered."""
    async with async_session() as db:
        if repository_id:
            events = await daemon_crud.get_events_for_repo(
                db, repository_id, status, limit
            )
        else:
            events = await daemon_crud.get_all_events(db, status, limit)

    result = []
    for e in events:
        # Fetch triage decision for each event
        async with async_session() as db:
            triage = await daemon_crud.get_triage_for_event(db, e.id)

        result.append(
            EventResponse(
                id=e.id,
                repository_id=e.repository_id,
                source=e.source,
                event_type=e.event_type,
                title=e.title,
                external_url=e.external_url,
                status=e.status,
                triage_decision=triage.decision if triage else None,
                triage_confidence=triage.confidence if triage else None,
                triage_reasoning=triage.reasoning if triage else None,
                triage_category=triage.category if triage else None,
                triage_estimated_size=triage.estimated_size if triage else None,
                created_at=e.created_at.isoformat() if e.created_at else "",
            )
        )
    return result


@router.get("/pending", response_model=list[EventResponse])
async def list_pending_approvals(
    limit: int = Query(50, le=200),
    user: User = Depends(get_current_user),
):
    """List events waiting for human approval."""
    async with async_session() as db:
        events = await daemon_crud.get_pending_approvals(db, limit)

    result = []
    for e in events:
        async with async_session() as db:
            triage = await daemon_crud.get_triage_for_event(db, e.id)

        result.append(
            EventResponse(
                id=e.id,
                repository_id=e.repository_id,
                source=e.source,
                event_type=e.event_type,
                title=e.title,
                external_url=e.external_url,
                status=e.status,
                triage_decision=triage.decision if triage else None,
                triage_confidence=triage.confidence if triage else None,
                triage_reasoning=triage.reasoning if triage else None,
                triage_category=triage.category if triage else None,
                triage_estimated_size=triage.estimated_size if triage else None,
                created_at=e.created_at.isoformat() if e.created_at else "",
            )
        )
    return result


@router.post("/{event_id}/approve")
async def approve_event(
    event_id: str, user: User = Depends(get_current_user)
):
    """Approve a pending event — dispatches it to the swarm."""
    from main import daemon_instance

    result = await daemon_instance.orchestrator.approve_event(event_id)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.post("/{event_id}/reject")
async def reject_event(
    event_id: str, user: User = Depends(get_current_user)
):
    """Reject a pending event."""
    from main import daemon_instance

    result = await daemon_instance.orchestrator.reject_event(event_id)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result
