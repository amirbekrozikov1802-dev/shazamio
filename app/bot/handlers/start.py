"""Start, help, privacy, and language selection handlers."""

from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, Message

from app.bot.i18n import SUPPORTED_LANGS, t
from app.bot.keyboards import language_keyboard
from app.db.repo import set_user_lang
from app.db.session import get_session

router = Router(name="start")


@router.message(CommandStart())
async def cmd_start(message: Message, lang: str = "uz") -> None:
    name = escape(message.from_user.first_name if message.from_user else "do'st")
    await message.answer(
        t(lang, "welcome", name=name),
        reply_markup=language_keyboard(),
        parse_mode="HTML",
    )


@router.message(Command("help"))
async def cmd_help(message: Message, lang: str = "uz") -> None:
    await message.answer(t(lang, "help"), parse_mode="HTML")


@router.message(Command("privacy"))
async def cmd_privacy(message: Message, lang: str = "uz") -> None:
    await message.answer(t(lang, "privacy"), parse_mode="HTML")


@router.message(Command("lang"))
async def cmd_lang(message: Message, lang: str = "uz") -> None:
    await message.answer("🌐 Tilni tanlang / Выберите язык / Choose language:", reply_markup=language_keyboard())


@router.callback_query(F.data.startswith("lang:"))
async def cb_set_lang(callback: CallbackQuery) -> None:
    if not callback.data or not callback.from_user:
        return
    chosen = callback.data.split(":", 1)[1]
    if chosen not in SUPPORTED_LANGS:
        chosen = "uz"

    async with get_session() as session:
        await set_user_lang(session, callback.from_user.id, chosen)

    await callback.answer(t(chosen, "lang_updated"))
    if callback.message:
        await callback.message.answer(t(chosen, "lang_updated"))
