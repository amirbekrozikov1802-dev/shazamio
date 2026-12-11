"""Helper for sending or updating recognition results cleanly."""

from aiogram import Bot
import structlog

from app.bot.formatter import format_track_caption
from app.bot.keyboards import track_result_keyboard
from app.db.models import Track

logger = structlog.get_logger(__name__)


async def deliver_track_result(
    bot: Bot,
    *,
    chat_id: int,
    status_message_id: int | None,
    track: Track,
    lang: str,
    confidence: float | None = None,
    confidence_threshold: float = 0.6,
    request_id: int | None = None,
    has_alternatives: bool = False,
    enable_mp3: bool = True,
) -> None:
    """Send track result (with cover art when available) and clean up status message."""
    low_conf = confidence is not None and 0 < confidence < confidence_threshold
    caption = format_track_caption(
        track,
        lang,
        confidence=confidence,
        low_confidence=low_conf,
    )
    kb = track_result_keyboard(
        track,
        lang,
        request_id=request_id,
        alt_index=0,
        has_alternatives=has_alternatives,
        low_confidence=low_conf,
        enable_mp3=enable_mp3,
    )

    if track.cover_url:
        try:
            await bot.send_photo(
                chat_id=chat_id,
                photo=track.cover_url,
                caption=caption,
                reply_markup=kb,
                parse_mode="HTML",
            )
            if status_message_id is not None:
                try:
                    await bot.delete_message(chat_id=chat_id, message_id=status_message_id)
                except Exception:
                    pass
            return
        except Exception as exc:
            logger.debug("send_photo_fallback_to_text", error=str(exc))

    if status_message_id is not None:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=status_message_id,
                text=caption,
                reply_markup=kb,
                parse_mode="HTML",
            )
            return
        except Exception:
            pass

    await bot.send_message(
        chat_id=chat_id,
        text=caption,
        reply_markup=kb,
        parse_mode="HTML",
    )


async def update_status_message(
    bot: Bot,
    *,
    chat_id: int,
    status_message_id: int | None,
    text: str,
) -> None:
    """Edit status message or send a new message if editing fails."""
    if status_message_id is not None:
        try:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=status_message_id,
                text=text,
                parse_mode="HTML",
            )
            return
        except Exception:
            pass
    await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
