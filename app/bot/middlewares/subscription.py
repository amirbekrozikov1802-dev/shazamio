"""Mandatory channel subscription check middleware."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatMemberStatus
from aiogram.types import CallbackQuery, Message, TelegramObject

from app.bot.i18n import t
from app.bot.keyboards import subscription_keyboard
from app.config import Settings
from app.db.models import Channel
from app.db.repo import list_active_channels
from app.db.session import get_session

ALLOWED_MEMBER_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.CREATOR,
}


async def find_missing_channels(bot: Bot, user_id: int) -> list[Channel]:
    """Return active mandatory channels the user has not joined yet."""
    async with get_session() as session:
        channels = await list_active_channels(session)

    if not channels:
        return []

    missing: list[Channel] = []
    for ch in channels:
        try:
            member = await bot.get_chat_member(chat_id=ch.chat_id, user_id=user_id)
            if member.status not in ALLOWED_MEMBER_STATUSES:
                missing.append(ch)
        except Exception:
            # If bot lacks admin rights in channel, don't block the user
            continue
    return missing


class SubscriptionMiddleware(BaseMiddleware):
    """Gate recognition actions behind active mandatory channels."""

    def __init__(self, settings: Settings) -> None:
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

        # Allow /start, /lang, /help, /privacy and language/sub callbacks
        if isinstance(event, Message) and event.text:
            cmd = event.text.split()[0].lower()
            if cmd in {"/start", "/help", "/lang", "/privacy"}:
                return await handler(event, data)
        if isinstance(event, CallbackQuery) and event.data:
            if event.data.startswith(("lang:", "sub:")):
                return await handler(event, data)

        bot: Bot = data["bot"]
        missing = await find_missing_channels(bot, tg_user.id)
        if not missing:
            return await handler(event, data)

        lang = data.get("lang", "uz")
        kb = subscription_keyboard(missing, lang)
        if isinstance(event, Message):
            await event.answer(t(lang, "subscribe_required"), reply_markup=kb)
        elif isinstance(event, CallbackQuery):
            await event.answer(t(lang, "subscribe_still_missing"), show_alert=True)
            if event.message:
                await event.message.answer(t(lang, "subscribe_required"), reply_markup=kb)
        return None
