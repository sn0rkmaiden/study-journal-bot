import asyncio
from types import SimpleNamespace

import fakeredis.aioredis
import pytest

from study_journal.core.redis_access import RedisAccess
from study_journal.telegram.access import AccessMiddleware


class FakeRedis:
    def __init__(self):
        self.allowed = set()
        self.calls = []

    async def sadd(self, key, *users):
        self.allowed.update(users)

    async def sismember(self, key, user):
        return user in self.allowed

    async def eval(self, script, keys, key, capacity, refill):
        self.calls.append((keys, key, capacity, refill))
        return 1 if len(self.calls) == 1 else 0


@pytest.mark.asyncio
async def test_real_bucket_script_refills_and_survives_access_recreation():
    redis = fakeredis.aioredis.FakeRedis()
    try:
        access = RedisAccess(redis, capacity=2, refill_seconds=0.1)
        assert await access.take_token(1)
        assert await access.take_token(1)
        assert not await access.take_token(1)
        assert await access.take_token(2)
        restarted = RedisAccess(redis, capacity=2, refill_seconds=0.1)
        assert not await restarted.take_token(1)
        await asyncio.sleep(0.12)
        assert await restarted.take_token(1)
    finally:
        await redis.aclose()


@pytest.mark.asyncio
async def test_whitelist_and_bucket_use_redis():
    redis = FakeRedis()
    access = RedisAccess(redis, capacity=2, refill_seconds=5)
    await access.seed([101])
    assert await access.is_allowed(101)
    assert not await access.is_allowed(202)
    assert await access.take_token(101)
    assert not await access.take_token(101)
    assert redis.calls == [(1, "bot:bucket:101", 2, 5), (1, "bot:bucket:101", 2, 5)]


@pytest.mark.asyncio
async def test_middleware_blocks_unlisted_and_limited_users():
    redis = FakeRedis()
    access = RedisAccess(redis, capacity=1, refill_seconds=5)
    await access.seed([101])
    middleware = AccessMiddleware(access)
    answers = []
    handled = []

    async def answer(text):
        answers.append(text)

    async def handler(event, data):
        handled.append(event.from_user.id)

    def message(user, text="study note"):
        return SimpleNamespace(from_user=SimpleNamespace(id=user), text=text, answer=answer)

    await middleware(handler, message(202, "/myid"), {})
    await middleware(handler, message(202), {})
    await middleware(handler, message(101), {})
    await middleware(handler, message(101), {})
    assert handled == [101]
    assert answers == [
        "Your Telegram user ID: 202",
        "Access restricted.",
        "Please wait before sending another message.",
    ]
