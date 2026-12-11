"""Handler for uploaded audio, voice, video, and video_note messages."""

from aiogram import F, Router
from aiogram.types import Message
from arq.connections import ArqRedis

from app.bot.i18n import t
from app.config import Settings
from app.db.models import User
from app.db.repo import create_request
from app.db.session import get_session
from app.services.cache import RedisService

router = Router(name="media")

TELEGRAM_BOT_DOWNLOAD_LIMIT = 20 * 1024 * 1024  # 20 MB Bot API limit


def _extract_media_info(message: Message) -> tuple[str, str, int | None, str] | None:
    if message.voice:
        return ("voice", message.voice.file_id, message.voice.file_size, ".ogg")
    if message.audio:
        return ("file", message.audio.file_id, message.audio.file_size, ".mp3")
    if message.video:
        return ("file", message.video.file_id, message.video.file_size, ".mp4")
    if message.video_note:
        return ("voice", message.video_note.file_id, message.video_note.file_size, ".mp4")
    if message.document and (message.document.mime_type or "").startswith(("audio/", "video/")):
        ext = ".mp4" if (message.document.mime_type or "").startswith("video/") else ".mp3"
        return ("file", message.document.file_id, message.document.file_size, ext)
    return None


@router.message(F.voice | F.audio | F.video | F.video_note | F.document)
async def handle_media_message(
    message: Message,
    db_user: User,
    lang: str,
    settings: Settings,
    redis_service: RedisService,
    arq_pool: ArqRedis,
) -> None:
    extracted = _extract_media_info(message)
    if extracted is None:
        return

    source, file_id, file_size, file_ext = extracted
    if file_size and file_size > TELEGRAM_BOT_DOWNLOAD_LIMIT:
        await message.answer(t(lang, "file_too_large"))
        return

    if not db_user.is_premium and db_user.id not in settings.admin_ids:
        allowed, _ = await redis_service.check_and_increment_daily_quota(
            db_user.id, db_user.daily_limit
        )
        if not allowed:
            await message.answer(t(lang, "daily_limit_reached", limit=db_user.daily_limit))
            return

    async with get_session() as session:
        req = await create_request(
            session,
            user_id=db_user.id,
            source=source,
            status="pending",
        )

    status_msg = await message.answer(t(lang, "searching"))
    await arq_pool.enqueue_job(
        "process_file_request",
        request_id=req.id,
        chat_id=message.chat.id,
        status_message_id=status_msg.message_id,
        file_id=file_id,
        file_ext=file_ext,
        lang=lang,
    )
