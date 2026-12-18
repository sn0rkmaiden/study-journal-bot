"""Simulate concurrent users against Redis, SQLite, the queue, and a mock model."""

import argparse
import asyncio
import json
import logging
import tempfile
import time
from pathlib import Path

import fakeredis.aioredis
import httpx

from study_journal.core.journal import Busy, Questions, Store
from study_journal.core.redis_access import RedisAccess


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = int(position)
    return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (position - low)


class QueueEvents(logging.Handler):
    def __init__(self):
        super().__init__()
        self.waits: list[float] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            data = json.loads(record.getMessage())
        except ValueError:
            return
        if data.get("event") == "model_started":
            self.waits.append(float(data["queue_wait_seconds"]) * 1000)


async def run(
    users: int = 10, messages_per_user: int = 2, model_delay: float = 0.15, queue_capacity: int = 8
) -> dict[str, int | float]:
    if users < 1 or messages_per_user < 1 or model_delay < 0 or queue_capacity < 1:
        raise ValueError("Users, messages, and queue capacity must be positive; delay must be nonnegative")

    async def model(_: httpx.Request) -> httpx.Response:
        await asyncio.sleep(model_delay)
        return httpx.Response(200, json={"choices": [{"message": {"content": "What will you try next?"}}]})

    redis = fakeredis.aioredis.FakeRedis()
    access = RedisAccess(redis, capacity=1, refill_seconds=60)
    await access.seed(list(range(1, users + 1)))
    counts = {"rate_limited": 0, "queue_overload": 0, "queued": 0, "model_success": 0}
    latencies: list[float] = []
    events = QueueEvents()
    logger = logging.getLogger("journal")
    old_level = logger.level
    logger.setLevel(logging.INFO)
    logger.addHandler(events)
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as directory:
            store = Store()
            await store.open(Path(directory) / "load.db")
            questions = Questions(
                store,
                "http://mock-model/v1",
                "mock-model",
                capacity=queue_capacity,
                transport=httpx.MockTransport(model),
            )
            questions.start()
            try:

                async def send(user: int, sequence: int) -> None:
                    if not await access.is_allowed(user):
                        raise RuntimeError("Seeded user missing from allowlist")
                    if not await access.take_token(user):
                        counts["rate_limited"] += 1
                        return
                    begin = time.monotonic()
                    try:
                        future = await questions.submit(user, f"User {user} study note {sequence}")
                    except Busy:
                        counts["queue_overload"] += 1
                        return
                    counts["queued"] += 1
                    if await future:
                        counts["model_success"] += 1
                    latencies.append((time.monotonic() - begin) * 1000)

                for sequence in range(messages_per_user):
                    await asyncio.gather(*(send(user, sequence) for user in range(1, users + 1)))
                saved = 0
                for user in range(1, users + 1):
                    saved += (await store.stats(user))["entries"]
            finally:
                await questions.close()
                await store.close()
    finally:
        logger.removeHandler(events)
        logger.setLevel(old_level)
        await redis.aclose()

    duration = time.monotonic() - started
    return {
        "simulated_users": users,
        "total_messages": users * messages_per_user,
        "rate_limited": counts["rate_limited"],
        "queue_overload": counts["queue_overload"],
        "queued": counts["queued"],
        "model_success": counts["model_success"],
        "saved_user_messages": saved,
        "response_p50_ms": round(percentile(latencies, 0.5), 1),
        "response_p95_ms": round(percentile(latencies, 0.95), 1),
        "queue_wait_p95_ms": round(percentile(events.waits, 0.95), 1),
        "model_requests_per_second": round(counts["model_success"] / duration, 2),
        "elapsed_seconds": round(duration, 2),
    }


async def run_sweep(
    user_counts: tuple[int, ...] = (1, 2, 3, 5, 10),
    messages_per_user: int = 2,
    model_delay: float = 0.15,
    queue_capacity: int = 8,
) -> list[dict[str, int | float]]:
    return [await run(users, messages_per_user, model_delay, queue_capacity) for users in user_counts]


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulate users against a mock bot and model")
    parser.add_argument("--users", type=int, default=10)
    parser.add_argument("--messages", type=int, default=2)
    parser.add_argument("--model-delay", type=float, default=0.15)
    parser.add_argument("--queue-capacity", type=int, default=8)
    parser.add_argument("--sweep", action="store_true", help="Run 1, 2, 3, 5, and 10 concurrent users")
    args = parser.parse_args()
    report = (
        asyncio.run(
            run_sweep(messages_per_user=args.messages, model_delay=args.model_delay, queue_capacity=args.queue_capacity)
        )
        if args.sweep
        else asyncio.run(run(args.users, args.messages, args.model_delay, args.queue_capacity))
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
