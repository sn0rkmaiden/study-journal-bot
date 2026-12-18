"""Exercise real aiogram routing; replace only Telegram and model transports."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from aiogram import Bot, Dispatcher
from aiogram.types import Update

from study_journal.core.journal import Questions
from study_journal.telegram import handlers as app


class TelegramTests(unittest.IsolatedAsyncioTestCase):
    async def test_commands_entry_reflection_and_schedule(self):
        replies = []

        async def telegram(bot, method, **kwargs):
            replies.append((method.chat_id, method.text))
            return True

        async def polling(dp, bot, **kwargs):
            async def send(text, user=101, chat_type="private"):
                update = Update.model_validate(
                    {
                        "update_id": len(replies) + 1,
                        "message": {
                            "message_id": len(replies) + 1,
                            "date": 1795080000,
                            "chat": {"id": user, "type": chat_type},
                            "from": {"id": user, "is_bot": False, "first_name": "Test"},
                            "text": text,
                        },
                    }
                )
                await dp.feed_update(bot, update)

            await send("/start")
            self.assertIn("/reflection", replies[-1][1])
            await send("Studied calculus for 20 minutes")
            self.assertEqual(replies[-1][1], "Which topic did you study?")
            await send("/reflection")
            self.assertIn("Saved messages: 1", replies[-1][1])
            self.assertIn("Studied calculus", replies[-1][1])
            await send("/reflection", 202)
            self.assertIn("No saved study messages", replies[-1][1])
            await send("/schedule sun 19:00 Europe/Moscow")
            self.assertIn("configured", replies[-1][1])
            await send("/schedule")
            self.assertIn("sun 19:00 Europe/Moscow", replies[-1][1])
            await send("/schedule sun 99:00 Europe/Moscow")
            self.assertIn("valid weekday", replies[-1][1])
            await send("/schedule off")
            self.assertIn("disabled", replies[-1][1])
            await send("/stats")
            self.assertIn("Successful: 1", replies[-1][1])
            await send("/unknown")
            self.assertIn("Commands:", replies[-1][1])
            before = len(replies)
            await send("Group text", 303, "group")
            self.assertEqual(len(replies), before)

        def model(request):
            self.assertEqual(request.url.path, "/v1/chat/completions")
            self.assertEqual(json.loads(request.content)["model"], "test-model")
            return httpx.Response(200, json={"choices": [{"message": {"content": "Which topic did you study?"}}]})

        def questions(*args, **kwargs):
            return Questions(*args, **kwargs, transport=httpx.MockTransport(model))

        redis = SimpleNamespace(ping=AsyncMock(), aclose=AsyncMock())
        access = SimpleNamespace(
            seed=AsyncMock(), is_allowed=AsyncMock(return_value=True), take_token=AsyncMock(return_value=True)
        )

        async def run_as_leader(active):
            await active()

        leader = SimpleNamespace(run=run_as_leader)

        with tempfile.TemporaryDirectory(dir=".") as directory:
            env = {
                "TELEGRAM_BOT_TOKEN": "123456:TEST_TOKEN_NOT_REAL",
                "MODEL_API_BASE": "http://model.test/v1",
                "MODEL_ID": "test-model",
                "DATABASE_PATH": str(Path(directory) / "journal.db"),
            }
            with (
                patch.dict(os.environ, env),
                patch.object(Bot, "__call__", telegram),
                patch.object(Dispatcher, "start_polling", polling),
                patch.object(app, "Questions", questions),
                patch.object(app.Redis, "from_url", return_value=redis),
                patch.object(app, "RedisAccess", return_value=access),
                patch.object(app, "RedisLeader", return_value=leader),
            ):
                await app.main()


if __name__ == "__main__":
    unittest.main()
