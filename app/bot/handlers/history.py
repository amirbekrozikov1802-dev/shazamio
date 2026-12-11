"""User recognition history command."""

from html import escape

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from app.bot.i18n import t
from app.db.repo import list_user_history
from app.db.session import get_session

router = Router(name="history")


@router.message(Command("history"))
async def cmd_history(message: Message, lang: str = "uz") -> None:
    if not message.from_user:
        return

    async with get_session() as session:
        items = await list_user_history(session, message.from_user.id, limit=10)

    if not items:
        await message.answer(t(lang, "history_empty"))
        return

    lines = [t(lang, "history_header")]
    for idx, req in enumerate(items, start=1):
        if not req.track:
            continue
        lines.append(f"{idx}. 🎵 <b>{escape(req.track.title)}</b> — {escape(req.track.artist)}")

    await message.answer("\n".join(lines), parse_mode="HTML")
