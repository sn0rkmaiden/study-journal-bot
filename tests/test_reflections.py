import asyncio
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from study_journal.core.journal import Store
from study_journal.core.reflections import Reflections, next_due


def dt(value):
    return datetime.fromisoformat(value).replace(tzinfo=timezone.utc)


class Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=".")
        self.store = Store()
        await self.store.open(str(Path(self.tmp.name) / "test.db"))
        self.sent = []

        async def send(user, text):
            self.sent.append((user, text))

        self.service = Reflections(self.store, send)
        await self.service.open()

    async def asyncTearDown(self):
        await self.store.close()
        self.tmp.cleanup()

    async def add(self, user, text, when, role="user"):
        await self.store.db.execute(
            "INSERT INTO messages(user_id,role,content,created_at) VALUES(?,?,?,?)", (user, role, text, when)
        )
        await self.store.db.commit()

    async def test_window_isolation_and_facts(self):
        await self.add(1, "Boundary entry", "2026-11-12T12:00:00Z")
        await self.add(1, "Recent entry", "2026-11-19T11:59:59Z")
        await self.add(1, "Too old", "2026-11-12T11:59:59Z")
        await self.add(1, "At end", "2026-11-19T12:00:00Z")
        await self.add(2, "Other user", "2026-11-18T12:00:00Z")
        await self.add(1, "AI question", "2026-11-18T12:00:00Z", "assistant")
        text = await self.service.summary(1, dt("2026-11-19T12:00:00"), "Europe/Moscow")
        self.assertIn("Saved messages: 2", text)
        self.assertIn("Boundary entry", text)
        for excluded in ["Too old", "At end", "Other user", "AI question"]:
            self.assertNotIn(excluded, text)

    async def test_empty_week(self):
        self.assertIn("No saved study messages", await self.service.summary(1))

    async def test_local_activity_dates(self):
        await self.add(1, "A", "2026-11-18T20:30:00Z")
        await self.add(1, "B", "2026-11-18T21:30:00Z")
        self.assertIn(
            "Days with messages: 2", await self.service.summary(1, dt("2026-11-19T12:00:00"), "Europe/Moscow")
        )

    async def test_schedule_and_no_duplicate_after_reopen(self):
        due = await self.service.configure(1, "thu", "15:00", "Europe/Moscow", dt("2026-11-19T11:00:00"))
        self.assertEqual(due, dt("2026-11-19T12:00:00"))
        await self.service.tick(dt("2026-11-19T11:59:00"))
        self.assertEqual(len(self.sent), 0)
        await asyncio.gather(self.service.tick(due), self.service.tick(due))
        restarted = Reflections(self.store, self.service.send)
        await restarted.open()
        await restarted.tick(due)
        self.assertEqual(len(self.sent), 1)

    async def test_disable(self):
        await self.service.configure(1, "thu", "15:00", "Europe/Moscow", dt("2026-11-19T11:00:00"))
        await self.service.disable(1)
        await self.service.tick(dt("2026-11-19T12:00:00"))
        self.assertEqual(self.sent, [])

    async def test_failed_send_recorded_once(self):
        async def fail(user, text):
            raise RuntimeError("unavailable")

        self.service.send = fail
        await self.service.configure(1, "thu", "15:00", "Europe/Moscow", dt("2026-11-19T11:00:00"))
        await self.service.tick(dt("2026-11-19T12:00:00"))
        async with self.store.db.execute("SELECT status FROM deliveries") as c:
            self.assertEqual((await c.fetchone())[0], "failed")

    async def test_invalid_settings(self):
        for args in [("bad", "12:00", "UTC"), ("sun", "25:00", "UTC"), ("sun", "12", "UTC")]:
            with self.assertRaises(ValueError):
                await self.service.configure(1, *args)

    async def test_dst_gap_and_fold(self):
        self.assertEqual(next_due(dt("2026-03-07T12:00:00"), 6, 2, 30, "America/New_York"), dt("2026-03-08T07:30:00"))
        self.assertEqual(next_due(dt("2026-10-31T12:00:00"), 6, 1, 30, "America/New_York"), dt("2026-11-01T05:30:00"))

    async def test_long_summary_fits_telegram(self):
        for i in range(12):
            await self.add(1, "x" * 1000, "2026-11-18T12:00:00Z")
        text = await self.service.summary(1, dt("2026-11-19T12:00:00"))
        self.assertLess(len(text), 4000)
        self.assertIn("Saved messages: 12", text)


if __name__ == "__main__":
    unittest.main()
