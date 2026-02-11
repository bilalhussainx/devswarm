"""REST API routes for task management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.auth import get_current_user
from db.engine import async_session
from db import crud
from db.models import User

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


class CreateTaskRequest(BaseModel):
    feature_request: str
    mode: str = "local"
    repository_id: str | None = None


class ActivityResponse(BaseModel):
    id: str
    event_type: str
    agent_id: str
    agent_type: str
    message: str
    created_at: str

    class Config:
        from_attributes = True


class TaskResponse(BaseModel):
    id: str
    feature_request: str
    status: str
    mode: str
    branch_name: str | None
    pr_url: str | None
    result_summary: str | None
    error_message: str | None
    started_at: str | None
    completed_at: str | None
    created_at: str

    class Config:
        from_attributes = True


class TaskDetailResponse(TaskResponse):
    activities: list[ActivityResponse] = []


@router.get("", response_model=list[TaskResponse])
async def list_tasks(
    repository_id: str | None = None,
    user: User = Depends(get_current_user),
):
    """List tasks for the authenticated user, optionally filtered by repo."""
    async with async_session() as db:
        if repository_id:
            tasks = await crud.get_tasks_for_repo(db, repository_id)
        else:
            tasks = await crud.get_tasks_for_user(db, user.id)
    return [
        TaskResponse(
            id=t.id,
            feature_request=t.feature_request,
            status=t.status,
            mode=t.mode,
            branch_name=t.branch_name,
            pr_url=t.pr_url,
            result_summary=t.result_summary,
            error_message=t.error_message,
            started_at=t.started_at.isoformat() if t.started_at else None,
            completed_at=t.completed_at.isoformat() if t.completed_at else None,
            created_at=t.created_at.isoformat() if t.created_at else "",
        )
        for t in tasks
    ]


@router.post("", response_model=TaskResponse, status_code=201)
async def create_task(
    body: CreateTaskRequest,
    user: User = Depends(get_current_user),
):
    """Create a new agent task."""
    async with async_session() as db:
        task = await crud.create_agent_task(
            db,
            user_id=user.id,
            feature_request=body.feature_request,
            mode=body.mode,
            repository_id=body.repository_id,
        )
    return TaskResponse(
        id=task.id,
        feature_request=task.feature_request,
        status=task.status,
        mode=task.mode,
        branch_name=task.branch_name,
        pr_url=task.pr_url,
        result_summary=task.result_summary,
        error_message=task.error_message,
        started_at=task.started_at.isoformat() if task.started_at else None,
        completed_at=task.completed_at.isoformat() if task.completed_at else None,
        created_at=task.created_at.isoformat() if task.created_at else "",
    )


@router.get("/{task_id}", response_model=TaskDetailResponse)
async def get_task(task_id: str, user: User = Depends(get_current_user)):
    """Get task details including activity log."""
    async with async_session() as db:
        task = await crud.get_agent_task(db, task_id)
        if task is None or task.user_id != user.id:
            raise HTTPException(status_code=404, detail="Task not found")
        activities = await crud.get_activities_for_task(db, task_id)

    return TaskDetailResponse(
        id=task.id,
        feature_request=task.feature_request,
        status=task.status,
        mode=task.mode,
        branch_name=task.branch_name,
        pr_url=task.pr_url,
        result_summary=task.result_summary,
        error_message=task.error_message,
        started_at=task.started_at.isoformat() if task.started_at else None,
        completed_at=task.completed_at.isoformat() if task.completed_at else None,
        created_at=task.created_at.isoformat() if task.created_at else "",
        activities=[
            ActivityResponse(
                id=a.id,
                event_type=a.event_type,
                agent_id=a.agent_id,
                agent_type=a.agent_type,
                message=a.message,
                created_at=a.created_at.isoformat() if a.created_at else "",
            )
            for a in activities
        ],
    )
