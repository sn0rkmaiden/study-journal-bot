import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx

from study_journal.core.journal import Busy, Questions, Store


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=".")
        self.path = str(Path(self.tmp.name) / "test.db")
        self.store = Store()
        await self.store.open(self.path)
        self.services = []

    async def asyncTearDown(self):
        for service in self.services:
            await service.close()
        await self.store.close()
        self.tmp.cleanup()

    def service(self, handler, **options):
        service = Questions(
            self.store, "http://test/v1", "test-model", transport=httpx.MockTransport(handler), **options
        )
        service.start()
        self.services.append(service)
        return service

    async def test_success_api_history_stats(self):
        def handler(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "test-model")
            self.assertEqual(payload["messages"][-1]["content"], "Studied algebra")
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Which topic?"}}],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 3},
                },
            )

        future = await self.service(handler).submit(1, "Studied algebra")
        self.assertEqual(await asyncio.wait_for(future, 2), "Which topic?")
        self.assertEqual(len(await self.store.history(1)), 2)
        self.assertEqual(await self.store.history(2), [])
        self.assertEqual((await self.store.stats(1))["prompt_tokens"], 20)

    async def test_failure_keeps_entry(self):
        future = await self.service(lambda r: httpx.Response(503)).submit(1, "Entry")
        self.assertIsNone(await asyncio.wait_for(future, 2))
        self.assertEqual((await self.store.stats(1))["entries"], 1)
        self.assertEqual((await self.store.stats(1))["successful"], 0)

    async def test_skip(self):
        gate = asyncio.Event()

        async def handler(request):
            await gate.wait()
            return httpx.Response(200, json={"choices": [{"message": {"content": "Question?"}}]})

        service = self.service(handler)
        future = await service.submit(1, "Entry")
        service.skip(1)
        self.assertTrue(future.cancelled())
        gate.set()
        await asyncio.wait_for(service.queue.join(), 2)
        self.assertEqual(len(await self.store.history(1)), 1)

    async def test_bounded_queue_saves_overflow(self):
        gate = asyncio.Event()
        started = asyncio.Event()

        async def handler(request):
            started.set()
            await gate.wait()
            return httpx.Response(200, json={"choices": [{"message": {"content": "Question?"}}]})

        service = self.service(handler, capacity=1)
        await service.submit(1, "First")
        await started.wait()
        await service.submit(2, "Second")
        with self.assertRaises(Busy):
            await service.submit(3, "Overflow")
        self.assertEqual((await self.store.stats(3))["entries"], 1)
        gate.set()
        await asyncio.wait_for(service.queue.join(), 2)

    async def test_queue_position_tracks_active_and_waiting_requests(self):
        gate = asyncio.Event()
        started = asyncio.Event()

        async def handler(request):
            started.set()
            await gate.wait()
            return httpx.Response(200, json={"choices": [{"message": {"content": "Question?"}}]})

        service = self.service(handler)
        first = await service.submit(1, "First")
        await started.wait()
        second = await service.submit(2, "Second")
        third = await service.submit(3, "Third")
        self.assertEqual(service.position(1), 1)
        self.assertEqual(service.position(2), 2)
        self.assertEqual(service.position(3), 3)
        service.skip(2)
        self.assertEqual(service.position(3), 2)
        gate.set()
        await asyncio.wait_for(service.queue.join(), 2)
        self.assertTrue(first.done())
        self.assertTrue(second.cancelled())
        self.assertTrue(third.done())
        self.assertIsNone(service.position(3))

    async def test_persistence(self):
        await self.store.save(1, "user", "Remember me")
        await self.store.close()
        await self.store.open(self.path)
        self.assertEqual((await self.store.history(1))[0]["content"], "Remember me")


if __name__ == "__main__":
    unittest.main()
