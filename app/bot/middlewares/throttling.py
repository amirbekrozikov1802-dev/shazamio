"""Redis-backed per-user rate-limiting middleware."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.bot.i18n import t
from app.config import Settings
from app.services.cache import RedisService


class ThrottlingMiddleware(BaseMiddleware):
    """Limit requests per minute for non-admin users."""

    def __init__(self, redis_service: RedisService, settings: Settings) -> None:
        self.redis_service = redis_service
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or tg_user.id in self.settings.admin_ids:
            return await handler(event, data)

        # Allow /start, /help, /lang without throttling
        if isinstance(event, Message) and event.text and event.text.startswith("/"):
            return await handler(event, data)

        allowed = await self.redis_service.check_rate_limit(
            f"user:{tg_user.id}",
            max_requests=self.settings.rate_limit_per_min,
            window_seconds=60,
        )
        if not allowed:
            lang = data.get("lang", "uz")
            msg = t(lang, "rate_limited")
            if isinstance(event, Message):
                await event.answer(msg)
            elif isinstance(event, CallbackQuery):
                await event.answer(msg, show_alert=True)
            return None

        return await handler(event, data)
