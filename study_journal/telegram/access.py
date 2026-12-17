"""Telegram access gate backed by Redis."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import Message

from study_journal.core.redis_access import RedisAccess


class AccessMiddleware(BaseMiddleware):
    def __init__(self, access: RedisAccess):
        self.access = access

    async def __call__(  # type: ignore[override]
        self, handler: Callable[[Message, dict[str, Any]], Awaitable[Any]], event: Message, data: dict[str, Any]
    ) -> Any:
        if event.from_user is None:
            return None
        user = event.from_user.id
        if event.text == "/myid":
            await event.answer(f"Your Telegram user ID: {user}")
            return None
        if not await self.access.is_allowed(user):
            await event.answer("Access restricted.")
            return None
        if not await self.access.take_token(user):
            await event.answer("Please wait before sending another message.")
            return None
        return await handler(event, data)
