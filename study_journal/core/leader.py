"""Keep one active Telegram poller when several bot replicas share Redis."""

import asyncio
import contextlib
import secrets
from collections.abc import Awaitable, Callable

from redis.asyncio import Redis

RENEW = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('PEXPIRE', KEYS[1], ARGV[2]) else return 0 end"
RELEASE = "if redis.call('GET', KEYS[1]) == ARGV[1] then return redis.call('DEL', KEYS[1]) else return 0 end"


class RedisLeader:
    def __init__(self, redis: Redis, ttl_ms: int = 15000, retry_seconds: float = 1):
        if ttl_ms < 300 or retry_seconds <= 0:
            raise ValueError("Invalid lease settings")
        self.redis = redis
        self.ttl_ms = ttl_ms
        self.retry_seconds = retry_seconds
        self.key = "bot:telegram:leader"
        self.token = secrets.token_hex(16)

    async def renew(self) -> bool:
        return bool(await self.redis.eval(RENEW, 1, self.key, self.token, self.ttl_ms))  # type: ignore[misc]

    async def release(self) -> None:
        await self.redis.eval(RELEASE, 1, self.key, self.token)  # type: ignore[misc]

    async def heartbeat(self) -> bool:
        while True:
            await asyncio.sleep(self.ttl_ms / 3000)
            if not await self.renew():
                return False

    async def run(self, active: Callable[[], Awaitable[None]]) -> None:
        while not await self.redis.set(self.key, self.token, nx=True, px=self.ttl_ms):  # type: ignore[misc]
            await asyncio.sleep(self.retry_seconds)

        active_task = asyncio.ensure_future(active())
        heartbeat_task = asyncio.create_task(self.heartbeat())
        try:
            done, _ = await asyncio.wait((active_task, heartbeat_task), return_when=asyncio.FIRST_COMPLETED)
            if heartbeat_task in done:
                if await heartbeat_task is False:
                    raise RuntimeError("Telegram poller lease lost")
            await active_task
        finally:
            active_task.cancel()
            heartbeat_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await active_task
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat_task
            await self.release()
