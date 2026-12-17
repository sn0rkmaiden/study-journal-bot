import asyncio
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from study_journal.core.journal import event

UTC = timezone.utc
DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def stamp(value):
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def next_due(now, day, hour, minute, zone):
    """Next weekly wall-clock occurrence; first fold; gaps move forward."""
    tz = ZoneInfo(zone)
    local = now.astimezone(tz)
    for offset in range(8):
        date = local.date() + timedelta(days=offset)
        if date.weekday() != day:
            continue
        candidate = datetime(date.year, date.month, date.day, hour, minute, tzinfo=tz)
        # UTC roundtrip maps nonexistent spring-forward times to a real later time.
        candidate = candidate.astimezone(UTC).astimezone(tz)
        if candidate.astimezone(UTC) > now.astimezone(UTC):
            return candidate.astimezone(UTC)
    raise ValueError("No next occurrence")


class Reflections:
    def __init__(self, store, send):
        self.store, self.send = store, send
        self.lock = asyncio.Lock()

    async def open(self):
        await self.store.db.executescript("""
        CREATE TABLE IF NOT EXISTS schedules (
          user_id INTEGER PRIMARY KEY, day INTEGER NOT NULL, hour INTEGER NOT NULL,
          minute INTEGER NOT NULL, zone TEXT NOT NULL, due TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS deliveries (
          user_id INTEGER NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL,
          PRIMARY KEY(user_id,due));
        """)
        await self.store.db.commit()

    async def configure(self, user, day, clock, zone, now=None):
        if day.lower() not in DAYS:
            raise ValueError("Use mon, tue, wed, thu, fri, sat, or sun")
        parts = clock.split(":")
        if len(parts) != 2 or len(parts[0]) != 2 or len(parts[1]) != 2:
            raise ValueError("Use HH:MM")
        hour, minute = map(int, parts)
        if not 0 <= hour < 24 or not 0 <= minute < 60:
            raise ValueError("Invalid time")
        ZoneInfo(zone)
        now = now or datetime.now(UTC)
        weekday = DAYS.index(day.lower())
        due = next_due(now, weekday, hour, minute, zone)
        async with self.lock:
            await self.store.db.execute(
                "INSERT OR REPLACE INTO schedules VALUES(?,?,?,?,?,?)", (user, weekday, hour, minute, zone, stamp(due))
            )
            await self.store.db.commit()
        return due

    async def disable(self, user):
        async with self.lock:
            await self.store.db.execute("DELETE FROM schedules WHERE user_id=?", (user,))
            await self.store.db.commit()

    async def setting(self, user):
        async with self.store.db.execute(
            "SELECT day,hour,minute,zone,due FROM schedules WHERE user_id=?", (user,)
        ) as c:
            return await c.fetchone()

    async def summary(self, user, end=None, zone=None):
        end = end or datetime.now(UTC)
        setting = await self.setting(user)
        zone = zone or (setting[3] if setting else "UTC")
        tz = ZoneInfo(zone)
        local_end = end.astimezone(tz)
        start = (local_end - timedelta(days=7)).astimezone(UTC)
        async with self.store.db.execute(
            "SELECT id,content,created_at FROM messages WHERE user_id=? AND role='user' AND julianday(created_at)>=julianday(?) AND julianday(created_at)<julianday(?) ORDER BY id",
            (user, start.isoformat(), end.isoformat()),
        ) as c:
            rows = await c.fetchall()
        title = f"Study reflection\n{start.astimezone(tz):%d %b %H:%M} – {local_end:%d %b %H:%M} ({zone})\n"
        if not rows:
            return title + "\nNo saved study messages in this period. What would you like to record?"
        dates = {datetime.fromisoformat(row[2].replace("Z", "+00:00")).astimezone(tz).date() for row in rows}
        text = title + f"\nSaved messages: {len(rows)} (includes replies)\nDays with messages: {len(dates)}\n"
        text += "Study time is not calculated from free text.\n\nRecent excerpts from your own messages:\n"
        for ident, content, created in rows[-5:]:
            date = datetime.fromisoformat(created.replace("Z", "+00:00")).astimezone(tz)
            excerpt = " ".join(content.split())
            excerpt = excerpt[:300] + ("…" if len(excerpt) > 300 else "")
            text += f"[{ident}] {date:%d %b}: “{excerpt}”\n"
        text += "\nWhich of these experiences would you like to repeat or change next week?"
        return text

    async def tick(self, now=None):
        now = now or datetime.now(UTC)
        async with self.lock:
            async with self.store.db.execute(
                "SELECT user_id,day,hour,minute,zone,due FROM schedules WHERE due<=?", (stamp(now),)
            ) as c:
                schedules = await c.fetchall()
            for user, day, hour, minute, zone, due in schedules:
                next_time = stamp(next_due(now, day, hour, minute, zone))
                # Persist claim before sending: avoid duplicate sends on restart.
                cursor = await self.store.db.execute(
                    "INSERT OR IGNORE INTO deliveries VALUES(?,?,?)", (user, due, "claimed")
                )
                await self.store.db.execute("UPDATE schedules SET due=? WHERE user_id=?", (next_time, user))
                await self.store.db.commit()
                if cursor.rowcount != 1:
                    continue
                try:
                    text = await self.summary(user, now, zone)
                    await self.send(user, text)
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    status = "failed"
                    event("reflection_failed", error_type=type(exc).__name__)
                else:
                    status = "sent"
                    event("reflection_sent")
                await self.store.db.execute(
                    "UPDATE deliveries SET status=? WHERE user_id=? AND due=?", (status, user, due)
                )
                await self.store.db.commit()

    async def run(self):
        while True:
            try:
                await self.tick()
            except Exception as exc:
                event("scheduler_failed", error_type=type(exc).__name__)
            await asyncio.sleep(30)
