from __future__ import annotations

import fakeredis
import pytest

import swarm_queue.task_queue as tq
from swarm_queue.task_queue import SwarmTaskQueue


@pytest.fixture
def redis(monkeypatch):
    client = fakeredis.FakeAsyncRedis(decode_responses=True)

    async def fake_get_redis():
        return client

    monkeypatch.setattr(tq, "get_redis", fake_get_redis)
    return client


async def test_only_one_swarm_per_repo(redis):
    assert await SwarmTaskQueue.try_acquire("octo/demo", "task_1") is True
    assert await SwarmTaskQueue.try_acquire("octo/demo", "task_2") is False
    assert await SwarmTaskQueue.is_active("octo/demo") is True


async def test_release_frees_the_repo(redis):
    await SwarmTaskQueue.try_acquire("octo/demo", "task_1")
    await SwarmTaskQueue.release("octo/demo")
    assert await SwarmTaskQueue.is_active("octo/demo") is False
    assert await SwarmTaskQueue.try_acquire("octo/demo", "task_2") is True


async def test_active_lock_expires_if_the_process_dies(redis):
    await SwarmTaskQueue.try_acquire("octo/demo", "task_1")
    assert 0 < await redis.ttl("swarm:active:octo/demo") <= 3600


async def test_rate_limit_allows_up_to_the_limit(redis):
    results = [await SwarmTaskQueue.check_rate_limit("user_1", max_per_minute=3) for _ in range(4)]
    assert results == [True, True, True, False]
    assert 0 < await redis.ttl("swarm:rate:user_1") <= 60


async def test_rate_limit_key_without_ttl_is_repaired(redis):
    # Simulates a crash between INCR and EXPIRE on an earlier call
    await redis.set("swarm:rate:user_1", 2)
    await SwarmTaskQueue.check_rate_limit("user_1")
    assert await redis.ttl("swarm:rate:user_1") > 0


async def test_state_round_trip(redis):
    await SwarmTaskQueue.set_state("task_1", {"phase": "coding", "progress": 0.5})
    assert await SwarmTaskQueue.get_state("task_1") == {"phase": "coding", "progress": 0.5}
    assert await SwarmTaskQueue.get_state("missing") is None
