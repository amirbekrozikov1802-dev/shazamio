"""Handler for Instagram / YouTube / TikTok URLs."""

from aiogram import F, Router
from aiogram.types import Message
from arq.connections import ArqRedis

from app.bot.i18n import t
from app.bot.sender import deliver_track_result
from app.config import Settings
from app.db.models import User
from app.db.repo import create_request, get_cached_url, update_request
from app.db.session import get_session
from app.services.cache import RedisService
from app.services.url_validator import extract_first_url, validate_and_normalize_url

router = Router(name="link")


@router.message(F.text.regexp(r"https?://"))
async def handle_link_message(
    message: Message,
    db_user: User,
    lang: str,
    settings: Settings,
    redis_service: RedisService,
    arq_pool: ArqRedis,
) -> None:
    raw_url = extract_first_url(message.text or "")
    validated = validate_and_normalize_url(raw_url or "")
    if validated is None:
        await message.answer(t(lang, "unsupported_url"))
        return

    # 1. Check daily quota (admins and premium users are exempt)
    if not db_user.is_premium and db_user.id not in settings.admin_ids:
        allowed, _ = await redis_service.check_and_increment_daily_quota(
            db_user.id, db_user.daily_limit
        )
        if not allowed:
            await message.answer(t(lang, "daily_limit_reached", limit=db_user.daily_limit))
            return

    # 2. Check DB cache for instant response
    async with get_session() as session:
        cached = await get_cached_url(session, validated.url_hash)
        if cached and cached.track:
            req = await create_request(
                session,
                user_id=db_user.id,
                source=validated.source,
                url=validated.canonical_url,
                url_hash=validated.url_hash,
                status="done",
            )
            await update_request(
                session,
                req.id,
                status="done",
                method="cache",
                track_id=cached.track.id,
                confidence=cached.confidence,
                duration_ms=5,
            )
            await deliver_track_result(
                message.bot,
                chat_id=message.chat.id,
                status_message_id=None,
                track=cached.track,
                lang=lang,
                confidence=cached.confidence,
                confidence_threshold=settings.confidence_threshold,
                request_id=req.id,
                has_alternatives=False,
                enable_mp3=settings.enable_mp3_download,
            )
            return

        req = await create_request(
            session,
            user_id=db_user.id,
            source=validated.source,
            url=validated.canonical_url,
            url_hash=validated.url_hash,
            status="pending",
        )

    status_msg = await message.answer(t(lang, "searching"))
    await arq_pool.enqueue_job(
        "process_url_request",
        request_id=req.id,
        chat_id=message.chat.id,
        status_message_id=status_msg.message_id,
        url=validated.canonical_url,
        url_hash=validated.url_hash,
        lang=lang,
    )
