import asyncio

import fakeredis.aioredis
import pytest

from study_journal.core.leader import RedisLeader


@pytest.mark.asyncio
async def test_only_one_replica_is_active_and_standby_takes_over():
    redis = fakeredis.aioredis.FakeRedis()
    active = []
    first_started = asyncio.Event()
    second_started = asyncio.Event()

    async def serve(name, started):
        active.append(name)
        assert len(active) == 1
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            active.remove(name)

    first = asyncio.create_task(RedisLeader(redis, ttl_ms=500, retry_seconds=0.02).run(lambda: serve(1, first_started)))
    await asyncio.wait_for(first_started.wait(), 1)
    second = asyncio.create_task(
        RedisLeader(redis, ttl_ms=500, retry_seconds=0.02).run(lambda: serve(2, second_started))
    )
    await asyncio.sleep(0.08)
    assert not second_started.is_set()
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    await asyncio.wait_for(second_started.wait(), 1)
    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second
    assert active == []
    await redis.aclose()
