"""DevSwarm Orchestrator — FastAPI + Socket.IO server.

Events emitted TO the client (single channel):
    "swarm_event"  →  AgentEvent dict

Events received FROM the client:
    "start_swarm"     →  {feature_request: str, target_repo?: str}
    "human_approval"  →  {approved: bool, feedback: str}
    "cancel_swarm"    →  {}
"""

from __future__ import annotations

import asyncio
import logging
import sys
import traceback
from contextlib import asynccontextmanager

import socketio
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Force unbuffered stdout so print() shows in logs
logging.basicConfig(level=logging.INFO, stream=sys.stderr, force=True)
logger = logging.getLogger("devswarm")

from api.daemon import router as daemon_router
from api.events import router as events_router
from api.repos import router as repos_router
from api.tasks import router as tasks_router
from config import settings
from daemon.daemon import Daemon
from graph.nodes import set_human_approval_response
from graph.swarm_graph import build_swarm_graph
from utils.streaming import EventEmitter

# ── Socket.IO ───────────────────────────────────────────────────────────────

sio = socketio.AsyncServer(
    async_mode="asgi",
    cors_allowed_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://localhost:3003",
        "http://localhost:3004",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3004",
    ],
)

# ── Shared state ────────────────────────────────────────────────────────────

event_emitter = EventEmitter(sio)
human_approval_event = asyncio.Event()

# Build the compiled LangGraph
swarm_graph = build_swarm_graph(event_emitter, human_approval_event)

# Track the currently-running swarm task so it can be cancelled
_active_swarm_task: asyncio.Task | None = None

# Daemon singleton
daemon_instance = Daemon(event_emitter, sio)


# ── FastAPI lifespan ────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: auto-start daemon if configured
    if settings.DAEMON_ENABLED:
        await daemon_instance.start()
        print("[main] Daemon auto-started (DAEMON_ENABLED=true)")

    yield

    # Shutdown: stop daemon gracefully
    if daemon_instance.is_running:
        await daemon_instance.stop()
        print("[main] Daemon stopped on shutdown")


# ── FastAPI ─────────────────────────────────────────────────────────────────

app = FastAPI(
    title="DevSwarm Orchestrator",
    description="AI agent orchestrator backend",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:3002",
        "http://localhost:3003",
        "http://localhost:3004",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3004",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount REST API routers
app.include_router(repos_router)
app.include_router(tasks_router)
app.include_router(daemon_router)
app.include_router(events_router)


# ── REST endpoints ──────────────────────────────────────────────────────────


@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "service": "devswarm-orchestrator",
        "version": "0.2.0",
        "daemon_running": daemon_instance.is_running,
    }


# ── Socket.IO event handlers ───────────────────────────────────────────────


@sio.event
async def connect(sid, environ):
    logger.info(f"Client connected: {sid}")
    await sio.emit(
        "swarm_event",
        {
            "event_type": "connected",
            "agent_id": "server",
            "agent_type": "system",
            "task_id": None,
            "timestamp": None,
            "data": {"daemon_running": daemon_instance.is_running},
            "message": "Connected to DevSwarm orchestrator",
        },
        to=sid,
    )

    # Replay event history so late-joining clients see all prior events
    for past_event in event_emitter.history:
        await sio.emit("swarm_event", past_event.model_dump(mode="json"), to=sid)


@sio.event
async def disconnect(sid):
    logger.info(f"Client disconnected: {sid}")


@sio.event
async def start_swarm(sid, data):
    """Client requests to start the swarm with a feature request."""
    global _active_swarm_task

    feature_request = data.get("feature_request", "")
    if not feature_request:
        await sio.emit(
            "swarm_event",
            {
                "event_type": "swarm_failed",
                "agent_id": "server",
                "agent_type": "system",
                "task_id": None,
                "timestamp": None,
                "data": {"error": "feature_request is required"},
                "message": "Missing feature_request",
            },
            to=sid,
        )
        return

    # Cancel any existing swarm
    if _active_swarm_task and not _active_swarm_task.done():
        _active_swarm_task.cancel()

    # Clear event history for the new run
    event_emitter.clear_history()

    target_repo = data.get("target_repo", settings.TARGET_REPO_PATH)

    # Build session context from client payload
    mode = data.get("mode", "local")
    session_ctx: dict | None = None
    if mode == "github":
        session_ctx = {
            "mode": "github",
            "github_token": data.get("github_access_token", ""),
            "github_owner": data.get("github_owner", ""),
            "github_repo": data.get("github_repo", ""),
            "github_branch": data.get("github_branch", "main"),
            "user_id": data.get("user_id"),
            "task_db_id": data.get("task_db_id"),
        }

    logger.info(f"[swarm] Starting for: {feature_request}")
    logger.info(f"[swarm] Target repo: {target_repo} (mode: {mode})")

    # Build initial state
    initial_state = {
        "feature_request": feature_request,
        "target_repo_path": target_repo,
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

    _active_swarm_task = asyncio.create_task(_run_swarm(sid, initial_state))


async def _run_swarm(sid: str, initial_state: dict) -> None:
    """Execute the LangGraph in the background and handle errors."""
    try:
        final_state = await swarm_graph.ainvoke(initial_state)
        phase = final_state.get("current_phase", "unknown")
        error_log = final_state.get("error_log", [])
        if phase != "completed":
            logger.error(f"[swarm] Finished with phase={phase}, errors={error_log}")
        else:
            logger.info(f"[swarm] Completed successfully")
        await event_emitter.emit(
            "swarm_completed" if phase == "completed" else "swarm_failed",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={
                "final_phase": phase,
                "completed_tasks": final_state.get("completed_tasks", []),
                "failed_tasks": final_state.get("failed_tasks", []),
                "error_log": error_log,
            },
            message=f"Swarm finished with status: {phase}" + (f" — {error_log[0]}" if error_log else ""),
        )
    except asyncio.CancelledError:
        await event_emitter.emit(
            "swarm_failed",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={"reason": "cancelled"},
            message="Swarm cancelled by user",
        )
    except Exception as e:
        logger.error(f"[swarm] Error: {e}")
        logger.error(traceback.format_exc())
        await event_emitter.emit(
            "swarm_failed",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={"error": str(e), "traceback": traceback.format_exc()},
            message=f"Swarm failed: {e}",
        )


@sio.event
async def human_approval(sid, data):
    """Client sends approval/rejection for a human-in-the-loop pause."""
    logger.info(f"[swarm] Human approval received: {data}")
    set_human_approval_response(data)


@sio.event
async def cancel_swarm(sid, data=None):
    """Client requests cancellation of the running swarm."""
    global _active_swarm_task

    logger.info(f"[swarm] Cancel requested by {sid}")

    if _active_swarm_task and not _active_swarm_task.done():
        _active_swarm_task.cancel()
        _active_swarm_task = None
        await event_emitter.emit(
            "swarm_failed",
            agent_id="orchestrator",
            agent_type="orchestrator",
            data={"reason": "cancelled_by_user"},
            message="Swarm cancelled by user",
        )
    else:
        await sio.emit(
            "swarm_event",
            {
                "event_type": "swarm_failed",
                "agent_id": "server",
                "agent_type": "system",
                "task_id": None,
                "timestamp": None,
                "data": {"reason": "no_active_swarm"},
                "message": "No active swarm to cancel",
            },
            to=sid,
        )


# ── ASGI mounting ───────────────────────────────────────────────────────────

socket_app = socketio.ASGIApp(sio, other_asgi_app=app)


def start():
    """Entry point for running the server."""
    uvicorn.run(
        "main:socket_app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=True,
    )


if __name__ == "__main__":
    start()
