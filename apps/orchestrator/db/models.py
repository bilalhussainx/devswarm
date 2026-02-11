"""SQLAlchemy ORM models.

The users / accounts / sessions / verification_tokens tables are
designed to match the NextAuth.js Prisma adapter schema exactly.
Both Prisma (frontend) and SQLAlchemy (backend) share the same
PostgreSQL database.  Prisma owns migrations; SQLAlchemy reads/writes.

Custom tables (repositories, agent_tasks, agent_activities, repo_files)
are for the backend only.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


# ── NextAuth-compatible tables ────────────────────────────────────────────────


def _uuid() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    name: Mapped[str | None] = mapped_column(String, nullable=True)
    email: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    email_verified: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, name="emailVerified"
    )
    image: Mapped[str | None] = mapped_column(String, nullable=True)

    # Relationships
    accounts: Mapped[list[Account]] = relationship(back_populates="user", cascade="all, delete-orphan")
    sessions: Mapped[list[Session]] = relationship(back_populates="user", cascade="all, delete-orphan")
    repositories: Mapped[list[Repository]] = relationship(back_populates="user", cascade="all, delete-orphan")
    tasks: Mapped[list[AgentTask]] = relationship(back_populates="user", cascade="all, delete-orphan")


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"), name="userId"
    )
    type: Mapped[str] = mapped_column(String)
    provider: Mapped[str] = mapped_column(String)
    provider_account_id: Mapped[str] = mapped_column(String, name="providerAccountId")
    refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True, name="refresh_token")
    access_token: Mapped[str | None] = mapped_column(Text, nullable=True, name="access_token")
    expires_at: Mapped[int | None] = mapped_column(Integer, nullable=True, name="expires_at")
    token_type: Mapped[str | None] = mapped_column(String, nullable=True, name="token_type")
    scope: Mapped[str | None] = mapped_column(String, nullable=True)
    id_token: Mapped[str | None] = mapped_column(Text, nullable=True, name="id_token")
    session_state: Mapped[str | None] = mapped_column(String, nullable=True, name="session_state")

    # Relationship
    user: Mapped[User] = relationship(back_populates="accounts")

    __table_args__ = (
        UniqueConstraint("provider", "providerAccountId", name="uq_provider_account"),
    )


class Session(Base):
    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    session_token: Mapped[str] = mapped_column(
        String, unique=True, name="sessionToken"
    )
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"), name="userId"
    )
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Relationship
    user: Mapped[User] = relationship(back_populates="sessions")


class VerificationToken(Base):
    __tablename__ = "verification_tokens"

    identifier: Mapped[str] = mapped_column(String, primary_key=True)
    token: Mapped[str] = mapped_column(String, unique=True)
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))


# ── Custom DevSwarm tables ────────────────────────────────────────────────────


class Repository(Base):
    __tablename__ = "repositories"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE")
    )
    owner: Mapped[str] = mapped_column(String)
    name: Mapped[str] = mapped_column(String)
    full_name: Mapped[str] = mapped_column(String)
    default_branch: Mapped[str] = mapped_column(String, default="main")
    is_private: Mapped[bool] = mapped_column(Boolean, default=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String, nullable=True)
    last_ingested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now()
    )

    # Watch config (daemon)
    watch_ci: Mapped[bool] = mapped_column(Boolean, default=False)
    watch_issues: Mapped[bool] = mapped_column(Boolean, default=False)
    watch_prs: Mapped[bool] = mapped_column(Boolean, default=False)
    trigger_labels: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    auto_approve: Mapped[bool] = mapped_column(Boolean, default=False)
    max_fixes_per_day: Mapped[int] = mapped_column(Integer, default=5)
    polling_interval_seconds: Mapped[int] = mapped_column(Integer, default=300)
    last_polled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Relationships
    user: Mapped[User] = relationship(back_populates="repositories")
    tasks: Mapped[list[AgentTask]] = relationship(back_populates="repository", cascade="all, delete-orphan")
    files: Mapped[list[RepoFile]] = relationship(back_populates="repository", cascade="all, delete-orphan")
    events: Mapped[list["RepoEvent"]] = relationship(back_populates="repository", cascade="all, delete-orphan")

    __table_args__ = (
        UniqueConstraint("user_id", "full_name", name="uq_user_repo"),
    )


class AgentTask(Base):
    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE")
    )
    repository_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True
    )
    source_event_id: Mapped[str | None] = mapped_column(
        String, ForeignKey("repo_events.id", ondelete="SET NULL"), unique=True, nullable=True
    )
    feature_request: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        String, default="pending"
    )  # pending, running, completed, failed, cancelled
    mode: Mapped[str] = mapped_column(String, default="local")  # local, github
    branch_name: Mapped[str | None] = mapped_column(String, nullable=True)
    pr_url: Mapped[str | None] = mapped_column(String, nullable=True)
    result_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationships
    user: Mapped[User] = relationship(back_populates="tasks")
    repository: Mapped[Repository | None] = relationship(back_populates="tasks")
    source_event: Mapped["RepoEvent | None"] = relationship(back_populates="agent_task")
    activities: Mapped[list[AgentActivity]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )


class AgentActivity(Base):
    __tablename__ = "agent_activities"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    task_id: Mapped[str] = mapped_column(
        String, ForeignKey("agent_tasks.id", ondelete="CASCADE")
    )
    event_type: Mapped[str] = mapped_column(String)
    agent_id: Mapped[str] = mapped_column(String)
    agent_type: Mapped[str] = mapped_column(String)
    subtask_id: Mapped[str | None] = mapped_column(String, nullable=True)
    message: Mapped[str] = mapped_column(Text, default="")
    data_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationship
    task: Mapped[AgentTask] = relationship(back_populates="activities")


class RepoFile(Base):
    __tablename__ = "repo_files"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(
        String, ForeignKey("repositories.id", ondelete="CASCADE")
    )
    file_path: Mapped[str] = mapped_column(String)
    content_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    language: Mapped[str | None] = mapped_column(String, nullable=True)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    last_indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationship
    repository: Mapped[Repository] = relationship(back_populates="files")

    __table_args__ = (
        UniqueConstraint("repository_id", "file_path", name="uq_repo_file"),
    )


# ── Daemon tables ────────────────────────────────────────────────────────────


class RepoEvent(Base):
    __tablename__ = "repo_events"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    repository_id: Mapped[str] = mapped_column(
        String, ForeignKey("repositories.id", ondelete="CASCADE")
    )
    source: Mapped[str] = mapped_column(String)  # ci, issue, pr
    event_type: Mapped[str] = mapped_column(String)  # ci_failure, new_issue, stale_pr
    title: Mapped[str] = mapped_column(Text)
    external_id: Mapped[str | None] = mapped_column(String, nullable=True)
    external_url: Mapped[str | None] = mapped_column(String, nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    status: Mapped[str] = mapped_column(
        String, default="new"
    )  # new, triaged, pending_approval, approved, rejected, processing, completed, failed, skipped, rate_limited, too_complex
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=func.now(), onupdate=func.now()
    )

    # Relationships
    repository: Mapped[Repository] = relationship(back_populates="events")
    triage_decision: Mapped["TriageDecision | None"] = relationship(
        back_populates="event", uselist=False, cascade="all, delete-orphan"
    )
    agent_task: Mapped["AgentTask | None"] = relationship(back_populates="source_event")

    __table_args__ = (
        UniqueConstraint(
            "repository_id", "source", "external_id", name="uq_repo_event_external"
        ),
    )


class TriageDecision(Base):
    __tablename__ = "triage_decisions"

    id: Mapped[str] = mapped_column(String, primary_key=True, default=_uuid)
    event_id: Mapped[str] = mapped_column(
        String, ForeignKey("repo_events.id", ondelete="CASCADE"), unique=True
    )
    decision: Mapped[str] = mapped_column(String)  # auto_fix, needs_approval, skip, too_complex
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    reasoning: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str | None] = mapped_column(
        String, nullable=True
    )  # bug_fix, test_fix, config, dependency, feature, docs
    estimated_size: Mapped[str] = mapped_column(
        String, default="medium"
    )  # small, medium, large
    model_used: Mapped[str] = mapped_column(String, default="")
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    # Relationship
    event: Mapped[RepoEvent] = relationship(back_populates="triage_decision")


class DaemonState(Base):
    __tablename__ = "daemon_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    is_running: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_poll_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    repos_watched: Mapped[int] = mapped_column(Integer, default=0)
    total_events_today: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
