"""Arq background tasks for media recognition, MP3 delivery, and broadcasts."""

import asyncio
from html import escape
import os
from pathlib import Path
import shutil
import tempfile
import time
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramRetryAfter
from aiogram.types import FSInputFile, InlineKeyboardButton, InlineKeyboardMarkup
import structlog

from app.bot.i18n import t
from app.bot.sender import deliver_track_result, update_status_message
from app.config import Settings
from app.db.repo import (
    get_track_by_id,
    list_broadcast_user_ids,
    set_cached_url,
    set_track_tg_file_id,
    update_request,
    upsert_track,
)
from app.db.session import get_session
from app.services.audio import normalize_to_wav
from app.services.cache import RedisService
from app.services.downloader import (
    MediaDownloadError,
    MediaUnavailableError,
    PrivateMediaError,
    VideoTooLongError,
    download_audio_for_recognition,
    download_mp3,
)
from app.services.recognizer.pipeline import identify_audio

logger = structlog.get_logger(__name__)


async def _persist_and_deliver(
    *,
    bot: Bot,
    settings: Settings,
    request_id: int,
    chat_id: int,
    status_message_id: int | None,
    lang: str,
    started_at: float,
    output: Any,
    url: str | None = None,
    url_hash: str | None = None,
) -> None:
    duration_ms = int((time.monotonic() - started_at) * 1000)
    if not output.best:
        async with get_session() as session:
            await update_request(
                session,
                request_id,
                status="not_found",
                duration_ms=duration_ms,
            )
        await update_status_message(
            bot,
            chat_id=chat_id,
            status_message_id=status_message_id,
            text=t(lang, "not_found"),
        )
        return

    best = output.best
    alts_payload = [alt.to_dict() for alt in output.alternatives]
    async with get_session() as session:
        track = await upsert_track(
            session,
            title=best.title,
            artist=best.artist,
            album=best.album,
            year=best.year,
            isrc=best.isrc,
            spotify_url=best.links.get("spotify"),
            youtube_url=best.links.get("youtube"),
            apple_url=best.links.get("apple"),
            deezer_url=best.links.get("deezer"),
            cover_url=best.cover_url,
            lyrics_snippet=best.lyrics_snippet or (output.transcribed_text[:500] if output.transcribed_text else None),
            lyrics_url=best.lyrics_url,
        )
        await update_request(
            session,
            request_id,
            status="done",
            method=best.method,
            track_id=track.id,
            confidence=best.confidence,
            alternatives_json=alts_payload or None,
            duration_ms=duration_ms,
        )
        if url_hash and best.confidence >= settings.confidence_threshold:
            await set_cached_url(
                session,
                url_hash,
                track.id,
                confidence=best.confidence,
                canonical_url=url,
            )

    await deliver_track_result(
        bot,
        chat_id=chat_id,
        status_message_id=status_message_id,
        track=track,
        lang=lang,
        confidence=best.confidence,
        confidence_threshold=settings.confidence_threshold,
        request_id=request_id,
        has_alternatives=bool(alts_payload),
        enable_mp3=settings.enable_mp3_download,
    )


async def process_url_request(
    ctx: dict[str, Any],
    *,
    request_id: int,
    chat_id: int,
    status_message_id: int,
    url: str,
    url_hash: str,
    lang: str,
) -> None:
    bot: Bot = ctx["bot"]
    settings: Settings = ctx["settings"]
    started = time.monotonic()
    dl_res = None

    try:
        dl_res = await download_audio_for_recognition(
            url,
            max_media_duration_sec=settings.max_media_duration_sec,
            extract_max_seconds=settings.extract_max_seconds,
            max_bytes=settings.max_download_bytes,
            cookies_file=settings.ytdlp_cookies_file,
            proxy=settings.ytdlp_proxy,
        )
        async with get_session() as session:
            output = await identify_audio(
                dl_res.wav_path,
                settings,
                session=session,
                meta_track=dl_res.meta_track,
                meta_artist=dl_res.meta_artist,
                meta_album=dl_res.meta_album,
            )

        await _persist_and_deliver(
            bot=bot,
            settings=settings,
            request_id=request_id,
            chat_id=chat_id,
            status_message_id=status_message_id,
            lang=lang,
            started_at=started,
            output=output,
            url=url,
            url_hash=url_hash,
        )
    except PrivateMediaError as exc:
        await _fail_request(bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_private"))
    except MediaUnavailableError as exc:
        await _fail_request(bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_unavailable"))
    except VideoTooLongError as exc:
        max_min = max(1, settings.max_media_duration_sec // 60)
        await _fail_request(
            bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_too_long", max_min=max_min)
        )
    except MediaDownloadError as exc:
        await _fail_request(bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_generic"))
    except Exception as exc:
        logger.exception("process_url_request_failed", request_id=request_id, error=str(exc))
        await _fail_request(bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_generic"))
    finally:
        if dl_res is not None:
            dl_res.cleanup()


async def process_file_request(
    ctx: dict[str, Any],
    *,
    request_id: int,
    chat_id: int,
    status_message_id: int,
    file_id: str,
    file_ext: str,
    lang: str,
) -> None:
    bot: Bot = ctx["bot"]
    settings: Settings = ctx["settings"]
    started = time.monotonic()
    tmp_dir = tempfile.mkdtemp(prefix="tingla_tg_")

    try:
        tg_file = await bot.get_file(file_id)
        if not tg_file.file_path:
            raise RuntimeError("Missing file_path from Telegram")
        raw_path = os.path.join(tmp_dir, f"input{file_ext}")
        await bot.download_file(tg_file.file_path, destination=raw_path)

        wav_path = os.path.join(tmp_dir, "normalized.wav")
        await normalize_to_wav(raw_path, wav_path, max_seconds=settings.extract_max_seconds)

        async with get_session() as session:
            output = await identify_audio(wav_path, settings, session=session)

        await _persist_and_deliver(
            bot=bot,
            settings=settings,
            request_id=request_id,
            chat_id=chat_id,
            status_message_id=status_message_id,
            lang=lang,
            started_at=started,
            output=output,
        )
    except Exception as exc:
        logger.exception("process_file_request_failed", request_id=request_id, error=str(exc))
        await _fail_request(bot, request_id, chat_id, status_message_id, started, str(exc), t(lang, "err_generic"))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


async def download_and_send_mp3(
    ctx: dict[str, Any],
    *,
    track_id: int,
    chat_id: int,
    status_message_id: int,
    lang: str,
) -> None:
    bot: Bot = ctx["bot"]
    settings: Settings = ctx["settings"]
    tmp_dir: str | None = None

    try:
        async with get_session() as session:
            track = await get_track_by_id(session, track_id)
        if not track:
            await update_status_message(bot, chat_id=chat_id, status_message_id=status_message_id, text=t(lang, "mp3_failed"))
            return

        if track.tg_file_id:
            await bot.send_audio(chat_id=chat_id, audio=track.tg_file_id, title=track.title, performer=track.artist)
            await _safe_delete(bot, chat_id, status_message_id)
            return

        yt_url = track.youtube_url or ""
        is_direct_yt = "youtube.com/watch" in yt_url or "youtu.be/" in yt_url
        target = yt_url if is_direct_yt else f"{track.artist} - {track.title} audio"

        mp3_path, tmp_dir = await download_mp3(
            target,
            is_search=not is_direct_yt,
            cookies_file=settings.ytdlp_cookies_file,
            proxy=settings.ytdlp_proxy,
        )
        sent = await bot.send_audio(
            chat_id=chat_id,
            audio=FSInputFile(mp3_path, filename=f"{track.artist} - {track.title}.mp3"[:60]),
            title=track.title,
            performer=track.artist,
        )
        if sent.audio:
            async with get_session() as session:
                await set_track_tg_file_id(session, track.id, sent.audio.file_id)
        await _safe_delete(bot, chat_id, status_message_id)
    except Exception as exc:
        logger.warning("download_and_send_mp3_failed", track_id=track_id, error=str(exc))
        await update_status_message(
            bot, chat_id=chat_id, status_message_id=status_message_id, text=t(lang, "mp3_failed")
        )
    finally:
        if tmp_dir:
            shutil.rmtree(tmp_dir, ignore_errors=True)


async def run_broadcast(
    ctx: dict[str, Any],
    *,
    text: str,
    segment: str = "all",
    button_text: str = "",
    button_url: str = "",
    admin_chat_id: int | None = None,
) -> dict[str, int]:
    bot: Bot = ctx["bot"]
    redis_service: RedisService = ctx["redis_service"]

    async with get_session() as session:
        user_ids = await list_broadcast_user_ids(session, segment=segment)

    markup = None
    if button_text.strip() and button_url.strip().startswith(("http://", "https://")):
        markup = InlineKeyboardMarkup(
            inline_keyboard=[[InlineKeyboardButton(text=button_text.strip(), url=button_url.strip())]]
        )

    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.send_message(chat_id=uid, text=text, reply_markup=markup, parse_mode="HTML")
            sent += 1
        except TelegramRetryAfter as exc:
            await asyncio.sleep(float(exc.retry_after) + 0.5)
            try:
                await bot.send_message(chat_id=uid, text=text, reply_markup=markup, parse_mode="HTML")
                sent += 1
            except Exception:
                failed += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.04)  # ~25 messages/sec

    summary = {"total": len(user_ids), "sent": sent, "failed": failed}
    await redis_service.redis.hset(
        "broadcast:last",
        mapping={"total": str(len(user_ids)), "sent": str(sent), "failed": str(failed)},
    )

    if admin_chat_id:
        try:
            await bot.send_message(
                chat_id=admin_chat_id,
                text=(
                    f"📣 <b>Broadcast yakunlandi</b>\n"
                    f"Jami: {len(user_ids)} | ✅ Yuborildi: {sent} | ❌ Xato: {failed}"
                ),
                parse_mode="HTML",
            )
        except Exception:
            pass
    return summary


async def _fail_request(
    bot: Bot,
    request_id: int,
    chat_id: int,
    status_message_id: int,
    started_at: float,
    raw_error: str,
    user_message: str,
) -> None:
    duration_ms = int((time.monotonic() - started_at) * 1000)
    async with get_session() as session:
        await update_request(
            session,
            request_id,
            status="error",
            error_message=raw_error,
            duration_ms=duration_ms,
        )
    await update_status_message(
        bot,
        chat_id=chat_id,
        status_message_id=status_message_id,
        text=user_message,
    )


async def _safe_delete(bot: Bot, chat_id: int, message_id: int) -> None:
    try:
        await bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass
