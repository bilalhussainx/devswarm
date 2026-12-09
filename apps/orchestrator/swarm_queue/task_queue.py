"""Swarm task queue — deduplication and state tracking via Redis.

Prevents duplicate swarm runs on the same repo and provides lightweight
state tracking (active, completed, failed) without needing the full DB
for every status check.
"""

from __future__ import annotations

import json


from swarm_queue.redis_client import get_redis

# Redis key prefixes
_ACTIVE_PREFIX = "swarm:active:"
_RATE_LIMIT_PREFIX = "swarm:rate:"

# TTL for active task locks (auto-expire if the process crashes)
_ACTIVE_TTL = 3600  # 1 hour
_RATE_LIMIT_WINDOW = 60  # 1 minute


class SwarmTaskQueue:
    """Lightweight Redis-backed queue for swarm deduplication."""

    @staticmethod
    async def try_acquire(repo_key: str, task_id: str) -> bool:
        """Try to mark a repo as having an active swarm.

        Returns True if acquired (no other swarm running for this repo).
        Returns False if another swarm is already running.
        """
        redis = await get_redis()
        key = f"{_ACTIVE_PREFIX}{repo_key}"

        # SET NX (only if not exists) with TTL
        acquired = await redis.set(key, task_id, nx=True, ex=_ACTIVE_TTL)
        return bool(acquired)

    @staticmethod
    async def release(repo_key: str) -> None:
        """Release the active swarm lock for a repo."""
        redis = await get_redis()
        await redis.delete(f"{_ACTIVE_PREFIX}{repo_key}")

    @staticmethod
    async def is_active(repo_key: str) -> bool:
        """Check if a repo has an active swarm."""
        redis = await get_redis()
        return bool(await redis.exists(f"{_ACTIVE_PREFIX}{repo_key}"))

    @staticmethod
    async def check_rate_limit(user_id: str, max_per_minute: int = 5) -> bool:
        """Check if the user is within rate limits.

        Returns True if allowed, False if rate limited.
        """
        redis = await get_redis()
        key = f"{_RATE_LIMIT_PREFIX}{user_id}"
        count = await redis.incr(key)
        # Set the window on the first hit, and repair a key that lost its TTL
        # (e.g. a crash between INCR and EXPIRE), which would otherwise rate
        # limit the user forever.
        if count == 1 or await redis.ttl(key) == -1:
            await redis.expire(key, _RATE_LIMIT_WINDOW)
        return count <= max_per_minute

    @staticmethod
    async def set_state(task_id: str, state: dict) -> None:
        """Store transient task state in Redis (fast reads)."""
        redis = await get_redis()
        await redis.set(
            f"swarm:state:{task_id}",
            json.dumps(state),
            ex=7200,  # 2 hour TTL
        )

    @staticmethod
    async def get_state(task_id: str) -> dict | None:
        """Retrieve transient task state from Redis."""
        redis = await get_redis()
        data = await redis.get(f"swarm:state:{task_id}")
        if data:
            return json.loads(data)
        return None
