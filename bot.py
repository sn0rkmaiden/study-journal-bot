import asyncio
import logging
import os
import time
from zoneinfo import ZoneInfoNotFoundError

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from journal import Busy, Limited, Questions, Store, event
from reflections import DAYS, Reflections


async def main():
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    logging.getLogger("journal").setLevel(logging.INFO)
    store = Store()
    await store.open(os.environ.get("DATABASE_PATH", "data/journal.db"))
    questions = Questions(
        store,
        os.environ["MODEL_API_BASE"],
        os.environ["MODEL_ID"],
        os.environ.get("MODEL_API_KEY", ""),
        int(os.environ.get("QUEUE_SIZE", "8")),
        float(os.environ.get("RATE_LIMIT_SECONDS", "5")),
    )
    bot = Bot(os.environ["TELEGRAM_BOT_TOKEN"])
    reflections = Reflections(store, bot.send_message)
    await reflections.open()
    manual_last: dict[int, float] = {}
    dp = Dispatcher()
    dp.message.filter(F.chat.type == "private")

    @dp.message(CommandStart())
    async def start(message: Message):
        await message.answer(
            "Send a short study entry. I will save it and ask an optional follow-up. Replies are saved too. "
            "Use /skip to cancel a pending question and /stats for your usage. Questions are AI-generated and may be imperfect. "
            "Use /reflection for the last seven days, and /schedule to set weekly delivery."
        )

    @dp.message(Command("reflection"))
    async def reflection(message: Message):
        if message.from_user is None:
            return
        user = message.from_user.id
        now = time.monotonic()
        if now - manual_last.get(user, -100) < 5:
            await message.answer("Please wait five seconds before requesting another reflection.")
            return
        manual_last[user] = now
        await message.answer(await reflections.summary(user))

    @dp.message(Command("schedule"))
    async def schedule(message: Message):
        if message.from_user is None or message.text is None:
            return
        args = message.text.split()[1:]
        user = message.from_user.id
        if args == ["off"]:
            await reflections.disable(user)
            await message.answer("Automatic reflections disabled. /reflection still works.")
            return
        if not args:
            current = await reflections.setting(user)
            status = (
                "Not configured."
                if not current
                else f"Current: {DAYS[current[0]]} {current[1]:02}:{current[2]:02} {current[3]}. Next due (UTC): {current[4]}"
            )
            await message.answer(
                status
                + "\nSet with /schedule sun 19:00 Europe/Moscow\nDisable with /schedule off. Manual reflections use UTC until configured."
            )
            return
        try:
            if len(args) != 3:
                raise ValueError()
            due = await reflections.configure(user, *args)
        except (ValueError, ZoneInfoNotFoundError):
            await message.answer(
                "Use /schedule sun 19:00 Europe/Moscow with a valid weekday, 24-hour HH:MM, and IANA timezone."
            )
            return
        await message.answer(f"Weekly delivery configured. Next due (UTC): {due:%Y-%m-%d %H:%M}.")

    @dp.message(Command("skip"))
    async def skip(message: Message):
        if message.from_user is None:
            return
        questions.skip(message.from_user.id)
        await message.answer("Pending question skipped. Your saved entries remain.")

    @dp.message(Command("stats"))
    async def stats(message: Message):
        if message.from_user is None:
            return
        s = await store.stats(message.from_user.id)
        await message.answer(
            f"Saved messages: {s['entries']}\nModel requests: {s['requests']}\nSuccessful: {s['successful']}\n"
            f"Reported input tokens: {s['prompt_tokens'] if s['prompt_tokens'] is not None else 'unavailable'}\n"
            f"Reported output tokens: {s['completion_tokens'] if s['completion_tokens'] is not None else 'unavailable'}"
        )

    @dp.message(F.text.startswith("/"))
    async def unknown(message: Message):
        await message.answer("Commands: /start, /skip, /stats, /reflection, /schedule.")

    @dp.message(F.text)
    async def entry(message: Message):
        if message.from_user is None or message.text is None:
            return
        if len(message.text) > 1000:
            await message.answer("Please keep each entry under 1,000 characters. This entry was not saved.")
            return
        try:
            future = await questions.submit(message.from_user.id, message.text)
        except Limited:
            await message.answer("Please wait a few seconds before sending another entry. This message was not saved.")
            return
        except Busy:
            await message.answer("Saved. The question queue is busy, so no new question was added.")
            return
        await message.answer("Saved. Preparing an optional question; /skip cancels it.")
        try:
            answer = await future
        except asyncio.CancelledError:
            return
        await message.answer(
            answer[:4000] if answer else "Your entry is saved, but I could not generate a question this time."
        )

    @dp.message()
    async def unsupported(message: Message):
        await message.answer("Please send a text study entry.")

    questions.start()
    scheduler = asyncio.create_task(reflections.run())
    event("bot_started")
    try:
        await dp.start_polling(bot, close_bot_session=False)
    finally:
        scheduler.cancel()
        try:
            await scheduler
        except asyncio.CancelledError:
            pass
        await questions.close()
        await store.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
