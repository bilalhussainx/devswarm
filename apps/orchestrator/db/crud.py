"""Async CRUD operations for DevSwarm database models."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from db.models import (
    Account,
    AgentActivity,
    AgentTask,
    RepoFile,
    Repository,
    Session,
    User,
)


# ── User ──────────────────────────────────────────────────────────────────────


async def get_user_by_id(db: AsyncSession, user_id: str) -> User | None:
    return await db.get(User, user_id)


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()


# ── Session (NextAuth) ────────────────────────────────────────────────────────


async def get_session_by_token(db: AsyncSession, token: str) -> Session | None:
    result = await db.execute(
        select(Session)
        .options(selectinload(Session.user))
        .where(Session.session_token == token)
    )
    return result.scalar_one_or_none()


async def get_valid_session(db: AsyncSession, token: str) -> Session | None:
    """Return the session only if it hasn't expired."""
    session = await get_session_by_token(db, token)
    if session is None:
        return None
    # Prisma stores expires as timestamp without timezone; compare accordingly
    now = datetime.now(timezone.utc)
    expires = session.expires if session.expires.tzinfo else session.expires.replace(tzinfo=timezone.utc)
    if expires > now:
        return session
    return None


# ── Account (GitHub OAuth) ────────────────────────────────────────────────────


async def get_github_token_for_user(db: AsyncSession, user_id: str) -> str | None:
    """Return the GitHub access token from the user's OAuth account."""
    result = await db.execute(
        select(Account.access_token).where(
            Account.user_id == user_id,
            Account.provider == "github",
        )
    )
    return result.scalar_one_or_none()


# ── Repository ────────────────────────────────────────────────────────────────


async def get_repositories_for_user(
    db: AsyncSession, user_id: str
) -> list[Repository]:
    result = await db.execute(
        select(Repository)
        .where(Repository.user_id == user_id)
        .order_by(Repository.created_at.desc())
    )
    return list(result.scalars().all())


async def get_repository_by_id(
    db: AsyncSession, repo_id: str
) -> Repository | None:
    return await db.get(Repository, repo_id)


async def create_repository(
    db: AsyncSession,
    user_id: str,
    owner: str,
    name: str,
    full_name: str,
    default_branch: str = "main",
    is_private: bool = False,
    description: str | None = None,
    language: str | None = None,
) -> Repository:
    repo = Repository(
        user_id=user_id,
        owner=owner,
        name=name,
        full_name=full_name,
        default_branch=default_branch,
        is_private=is_private,
        description=description,
        language=language,
    )
    db.add(repo)
    await db.commit()
    await db.refresh(repo)
    return repo


async def delete_repository(db: AsyncSession, repo_id: str) -> bool:
    repo = await db.get(Repository, repo_id)
    if repo is None:
        return False
    await db.delete(repo)
    await db.commit()
    return True


# ── AgentTask ─────────────────────────────────────────────────────────────────


async def create_agent_task(
    db: AsyncSession,
    user_id: str,
    feature_request: str,
    mode: str = "local",
    repository_id: str | None = None,
) -> AgentTask:
    task = AgentTask(
        user_id=user_id,
        feature_request=feature_request,
        mode=mode,
        repository_id=repository_id,
        status="pending",
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return task


async def get_agent_task(db: AsyncSession, task_id: str) -> AgentTask | None:
    return await db.get(AgentTask, task_id)


async def get_tasks_for_user(
    db: AsyncSession, user_id: str, limit: int = 50
) -> list[AgentTask]:
    result = await db.execute(
        select(AgentTask)
        .where(AgentTask.user_id == user_id)
        .order_by(AgentTask.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def get_tasks_for_repo(
    db: AsyncSession, repository_id: str, limit: int = 50
) -> list[AgentTask]:
    result = await db.execute(
        select(AgentTask)
        .where(AgentTask.repository_id == repository_id)
        .order_by(AgentTask.created_at.desc())
        .limit(limit)
    )
    return list(result.scalars().all())


async def update_task_status(
    db: AsyncSession,
    task_id: str,
    status: str,
    error_message: str | None = None,
    result_summary: str | None = None,
    pr_url: str | None = None,
    branch_name: str | None = None,
) -> AgentTask | None:
    task = await db.get(AgentTask, task_id)
    if task is None:
        return None

    task.status = status

    if status == "running" and task.started_at is None:
        task.started_at = datetime.now(timezone.utc)
    if status in ("completed", "failed", "cancelled"):
        task.completed_at = datetime.now(timezone.utc)

    if error_message is not None:
        task.error_message = error_message
    if result_summary is not None:
        task.result_summary = result_summary
    if pr_url is not None:
        task.pr_url = pr_url
    if branch_name is not None:
        task.branch_name = branch_name

    await db.commit()
    await db.refresh(task)
    return task


# ── AgentActivity ─────────────────────────────────────────────────────────────


async def create_activity(
    db: AsyncSession,
    task_id: str,
    event_type: str,
    agent_id: str,
    agent_type: str,
    message: str = "",
    subtask_id: str | None = None,
    data_json: dict | None = None,
) -> AgentActivity:
    activity = AgentActivity(
        task_id=task_id,
        event_type=event_type,
        agent_id=agent_id,
        agent_type=agent_type,
        message=message,
        subtask_id=subtask_id,
        data_json=data_json,
    )
    db.add(activity)
    await db.commit()
    return activity


async def get_activities_for_task(
    db: AsyncSession, task_id: str, limit: int = 200
) -> list[AgentActivity]:
    result = await db.execute(
        select(AgentActivity)
        .where(AgentActivity.task_id == task_id)
        .order_by(AgentActivity.created_at.asc())
        .limit(limit)
    )
    return list(result.scalars().all())


# ── RepoFile ─────────────────────────────────────────────────────────────────


async def upsert_repo_file(
    db: AsyncSession,
    repository_id: str,
    file_path: str,
    content_hash: str | None = None,
    language: str | None = None,
    size_bytes: int = 0,
) -> RepoFile:
    """Insert or update a tracked file for a repository."""
    result = await db.execute(
        select(RepoFile).where(
            RepoFile.repository_id == repository_id,
            RepoFile.file_path == file_path,
        )
    )
    existing = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)

    if existing:
        existing.content_hash = content_hash
        existing.language = language
        existing.size_bytes = size_bytes
        existing.last_indexed_at = now
        await db.commit()
        await db.refresh(existing)
        return existing

    repo_file = RepoFile(
        repository_id=repository_id,
        file_path=file_path,
        content_hash=content_hash,
        language=language,
        size_bytes=size_bytes,
        last_indexed_at=now,
    )
    db.add(repo_file)
    await db.commit()
    await db.refresh(repo_file)
    return repo_file
