"""EventEmitter — broadcasts AgentEvent models over Socket.IO.

All events flow through a single ``"swarm_event"`` channel so the frontend
only needs one listener to drive the entire UI.

When a ``task_db_id`` is set (via ``set_task_db_id``), events are also
persisted to the ``agent_activities`` table in PostgreSQL.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import TYPE_CHECKING

from models.agent_event import AgentEvent

if TYPE_CHECKING:
    import socketio


class EventEmitter:
    """Serialises ``AgentEvent`` instances, keeps an in-memory history,
    and broadcasts them to every connected Socket.IO client on the
    ``"swarm_event"`` channel.

    Every agent receives a reference to the same ``EventEmitter`` so that
    all activity is visible to the frontend in real-time.
    """

    def __init__(self, sio: socketio.AsyncServer) -> None:
        self._sio = sio
        self.history: list[AgentEvent] = []
        self._task_db_id: str | None = None

    def set_task_db_id(self, task_db_id: str | None) -> None:
        """Set the current AgentTask DB row ID for event persistence."""
        self._task_db_id = task_db_id

    # ── Core emit ───────────────────────────────────────────────────────

    async def emit(
        self,
        event_type: str,
        agent_id: str,
        agent_type: str,
        *,
        task_id: str | None = None,
        data: dict | None = None,
        message: str = "",
    ) -> AgentEvent:
        """Build an ``AgentEvent``, store it, broadcast it, and return it."""
        event = AgentEvent(
            event_type=event_type,  # type: ignore[arg-type]
            agent_id=agent_id,
            agent_type=agent_type,
            task_id=task_id,
            timestamp=datetime.now(timezone.utc),
            data=data or {},
            message=message,
        )
        self.history.append(event)
        await self._sio.emit("swarm_event", event.model_dump(mode="json"))

        # Persist to database if a task is being tracked
        if self._task_db_id:
            await self._persist_activity(event)

        return event

    async def _persist_activity(self, event: AgentEvent) -> None:
        """Fire-and-forget save to agent_activities table."""
        try:
            from db.engine import async_session
            from db.crud import create_activity

            async with async_session() as db:
                await create_activity(
                    db,
                    task_id=self._task_db_id,
                    event_type=event.event_type,
                    agent_id=event.agent_id,
                    agent_type=event.agent_type,
                    message=event.message,
                    subtask_id=event.task_id,
                    data_json=event.data if event.data else None,
                )
        except Exception:
            pass  # Never let persistence failures crash the agent

    # ── Convenience helpers ─────────────────────────────────────────────

    async def emit_thinking(
        self,
        agent_id: str,
        agent_type: str,
        reasoning: str,
        task_id: str | None = None,
    ) -> AgentEvent:
        """Shortcut for streaming agent reasoning text to the frontend."""
        return await self.emit(
            "agent_thinking",
            agent_id=agent_id,
            agent_type=agent_type,
            task_id=task_id,
            data={"reasoning": reasoning},
            message=f"{agent_type} is thinking...",
        )

    async def emit_tool_call(
        self,
        agent_id: str,
        agent_type: str,
        tool_call_id: str,
        tool_name: str,
        tool_input: dict,
        task_id: str | None = None,
    ) -> AgentEvent:
        """Emit an ``agent_tool_call`` event before a tool executes."""
        return await self.emit(
            "agent_tool_call",
            agent_id=agent_id,
            agent_type=agent_type,
            task_id=task_id,
            data={
                "tool_call_id": tool_call_id,
                "tool_name": tool_name,
                "tool_input": tool_input,
            },
            message=f"Calling {tool_name}",
        )

    async def emit_tool_result(
        self,
        agent_id: str,
        agent_type: str,
        tool_call_id: str,
        tool_name: str,
        tool_output: dict,
        task_id: str | None = None,
    ) -> AgentEvent:
        """Emit an ``agent_tool_result`` event after a tool returns."""
        return await self.emit(
            "agent_tool_result",
            agent_id=agent_id,
            agent_type=agent_type,
            task_id=task_id,
            data={
                "tool_call_id": tool_call_id,
                "tool_name": tool_name,
                "tool_output": tool_output,
            },
            message=f"{tool_name} returned",
        )

    def clear_history(self) -> None:
        """Reset the event history (e.g. when a new swarm starts)."""
        self.history.clear()
