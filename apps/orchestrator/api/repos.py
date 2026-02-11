"""REST API routes for repository management."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api.auth import get_current_user
from db.engine import async_session
from db import crud
from db.models import User

router = APIRouter(prefix="/api/repos", tags=["repositories"])


class CreateRepoRequest(BaseModel):
    owner: str
    name: str
    full_name: str
    default_branch: str = "main"
    is_private: bool = False
    description: str | None = None
    language: str | None = None


class WatchConfigRequest(BaseModel):
    watch_ci: bool | None = None
    watch_issues: bool | None = None
    watch_prs: bool | None = None
    trigger_labels: list[str] | None = None
    auto_approve: bool | None = None
    max_fixes_per_day: int | None = None
    polling_interval_seconds: int | None = None


class RepoResponse(BaseModel):
    id: str
    owner: str
    name: str
    full_name: str
    default_branch: str
    is_private: bool
    description: str | None
    language: str | None
    # Watch config
    watch_ci: bool
    watch_issues: bool
    watch_prs: bool
    trigger_labels: list[str] | None
    auto_approve: bool
    max_fixes_per_day: int
    polling_interval_seconds: int
    last_polled_at: str | None
    created_at: str

    class Config:
        from_attributes = True


def _repo_to_response(repo) -> RepoResponse:
    """Convert a Repository model to a RepoResponse."""
    return RepoResponse(
        id=repo.id,
        owner=repo.owner,
        name=repo.name,
        full_name=repo.full_name,
        default_branch=repo.default_branch,
        is_private=repo.is_private,
        description=repo.description,
        language=repo.language,
        watch_ci=repo.watch_ci,
        watch_issues=repo.watch_issues,
        watch_prs=repo.watch_prs,
        trigger_labels=repo.trigger_labels,
        auto_approve=repo.auto_approve,
        max_fixes_per_day=repo.max_fixes_per_day,
        polling_interval_seconds=repo.polling_interval_seconds,
        last_polled_at=(
            repo.last_polled_at.isoformat() if repo.last_polled_at else None
        ),
        created_at=repo.created_at.isoformat() if repo.created_at else "",
    )


@router.get("", response_model=list[RepoResponse])
async def list_repos(user: User = Depends(get_current_user)):
    """List all connected repositories for the authenticated user."""
    async with async_session() as db:
        repos = await crud.get_repositories_for_user(db, user.id)
    return [_repo_to_response(r) for r in repos]


@router.post("", response_model=RepoResponse, status_code=201)
async def connect_repo(
    body: CreateRepoRequest,
    user: User = Depends(get_current_user),
):
    """Connect a GitHub repository to DevSwarm."""
    async with async_session() as db:
        repo = await crud.create_repository(
            db,
            user_id=user.id,
            owner=body.owner,
            name=body.name,
            full_name=body.full_name,
            default_branch=body.default_branch,
            is_private=body.is_private,
            description=body.description,
            language=body.language,
        )
    return _repo_to_response(repo)


@router.get("/{repo_id}", response_model=RepoResponse)
async def get_repo(repo_id: str, user: User = Depends(get_current_user)):
    """Get details of a connected repository."""
    async with async_session() as db:
        repo = await crud.get_repository_by_id(db, repo_id)
    if repo is None or repo.user_id != user.id:
        raise HTTPException(status_code=404, detail="Repository not found")
    return _repo_to_response(repo)


@router.delete("/{repo_id}", status_code=204)
async def disconnect_repo(repo_id: str, user: User = Depends(get_current_user)):
    """Disconnect a repository from DevSwarm."""
    async with async_session() as db:
        repo = await crud.get_repository_by_id(db, repo_id)
        if repo is None or repo.user_id != user.id:
            raise HTTPException(status_code=404, detail="Repository not found")
        await crud.delete_repository(db, repo_id)


@router.put("/{repo_id}/config", response_model=RepoResponse)
async def update_watch_config(
    repo_id: str,
    body: WatchConfigRequest,
    user: User = Depends(get_current_user),
):
    """Update watch configuration for a repository."""
    async with async_session() as db:
        repo = await crud.get_repository_by_id(db, repo_id)
        if repo is None or repo.user_id != user.id:
            raise HTTPException(status_code=404, detail="Repository not found")

        # Apply only provided fields
        for field, value in body.model_dump(exclude_none=True).items():
            setattr(repo, field, value)

        await db.commit()
        await db.refresh(repo)

    return _repo_to_response(repo)
