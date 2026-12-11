"""User registration, ban check, and language injection middleware."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.bot.i18n import t
from app.config import Settings
from app.db.repo import upsert_user
from app.db.session import get_session


class DbUserMiddleware(BaseMiddleware):
    """Ensure user exists in DB, reject banned users, and attach db_user + lang."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        tg_user = data.get("event_from_user")
        if tg_user is None or tg_user.is_bot:
            return await handler(event, data)

        referrer_id: int | None = None
        if isinstance(event, Message) and event.text and event.text.startswith("/start "):
            arg = event.text.split(maxsplit=1)[1].strip()
            if arg.isdigit():
                referrer_id = int(arg)

        async with get_session() as session:
            db_user, _ = await upsert_user(
                session,
                user_id=tg_user.id,
                username=tg_user.username,
                first_name=tg_user.first_name,
                referrer_id=referrer_id,
                default_daily_limit=self.settings.default_daily_limit,
            )

        if db_user.is_banned:
            msg = t(db_user.lang, "banned")
            if isinstance(event, Message):
                await event.answer(msg)
            elif isinstance(event, CallbackQuery):
                await event.answer(msg, show_alert=True)
            return None

        data["db_user"] = db_user
        data["lang"] = db_user.lang
        return await handler(event, data)
