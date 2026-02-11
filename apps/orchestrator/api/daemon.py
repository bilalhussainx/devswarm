"""REST API routes for daemon management."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from api.auth import get_current_user
from db.models import User

router = APIRouter(prefix="/api/daemon", tags=["daemon"])


class DaemonStatusResponse(BaseModel):
    is_running: bool
    started_at: str | None
    last_poll_at: str | None
    repos_watched: int
    total_events_today: int
    error_message: str | None


@router.get("", response_model=DaemonStatusResponse)
async def get_daemon_status(user: User = Depends(get_current_user)):
    """Get the current daemon status."""
    from main import daemon_instance

    status = await daemon_instance.get_status()
    return DaemonStatusResponse(**status)


@router.post("/start")
async def start_daemon(user: User = Depends(get_current_user)):
    """Start the daemon polling loop."""
    from main import daemon_instance

    started = await daemon_instance.start()
    return {"started": started, "message": "Daemon started" if started else "Already running"}


@router.post("/stop")
async def stop_daemon(user: User = Depends(get_current_user)):
    """Stop the daemon polling loop."""
    from main import daemon_instance

    stopped = await daemon_instance.stop()
    return {"stopped": stopped, "message": "Daemon stopped" if stopped else "Not running"}
