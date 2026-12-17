"""Redis-backed access list and atomic per-user token bucket."""

from redis.asyncio import Redis

BUCKET_SCRIPT = """
local now = redis.call('TIME')
local current = tonumber(now[1]) + tonumber(now[2]) / 1000000
local capacity = tonumber(ARGV[1])
local refill = tonumber(ARGV[2])
local old = redis.call('HMGET', KEYS[1], 'tokens', 'updated')
local tokens = tonumber(old[1]) or capacity
local updated = tonumber(old[2]) or current
tokens = math.min(capacity, tokens + math.max(0, current - updated) / refill)
local allowed = 0
if tokens >= 1 then
    tokens = tokens - 1
    allowed = 1
end
redis.call('HSET', KEYS[1], 'tokens', tokens, 'updated', current)
redis.call('EXPIRE', KEYS[1], math.ceil(capacity * refill * 2))
return allowed
"""


class RedisAccess:
    def __init__(self, redis: Redis, capacity: int = 1, refill_seconds: float = 5):
        if capacity < 1 or refill_seconds <= 0:
            raise ValueError("Invalid token bucket settings")
        self.redis = redis
        self.capacity = capacity
        self.refill_seconds = refill_seconds

    async def seed(self, users: list[int]) -> None:
        if users:
            await self.redis.sadd("bot:allowlist", *(str(user) for user in users))  # type: ignore[misc]

    async def is_allowed(self, user: int) -> bool:
        return bool(await self.redis.sismember("bot:allowlist", str(user)))  # type: ignore[misc]

    async def take_token(self, user: int) -> bool:
        result = await self.redis.eval(  # type: ignore[misc]
            BUCKET_SCRIPT, 1, f"bot:bucket:{user}", self.capacity, self.refill_seconds
        )
        return bool(result)
