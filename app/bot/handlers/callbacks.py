"""Inline button callback handlers (MP3, lyrics, alternatives, confirm, subscribe check)."""

from html import escape
import math

from aiogram import F, Router
from aiogram.types import CallbackQuery
from arq.connections import ArqRedis

from app.bot.formatter import format_track_caption
from app.bot.handlers.search import SEARCH_PAGE_SIZE
from app.bot.i18n import t
from app.bot.keyboards import subscription_keyboard, text_search_keyboard, track_result_keyboard
from app.bot.middlewares.subscription import find_missing_channels
from app.bot.sender import deliver_track_result
from app.config import Settings
from app.db.repo import (
    get_request_by_id,
    get_track_by_id,
    get_tracks_by_ids,
    set_cached_url,
    update_request,
    upsert_track,
)
from app.db.session import get_session
from app.services.cache import RedisService
from app.services.recognizer.base import TrackResult

router = Router(name="callbacks")


@router.callback_query(F.data == "noop")
async def cb_noop(callback: CallbackQuery) -> None:
    await callback.answer()


@router.callback_query(F.data.startswith("sp:"))
async def cb_search_page(
    callback: CallbackQuery,
    redis_service: RedisService,
    lang: str = "uz",
) -> None:
    if not callback.data or not callback.message:
        return
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return

    req_id = int(parts[1])
    page = int(parts[2])

    track_ids = await redis_service.get_search_results(req_id)
    async with get_session() as session:
        if not track_ids:
            req = await get_request_by_id(session, req_id)
            if req and req.alternatives_json:
                track_ids = [int(item["id"]) for item in req.alternatives_json if "id" in item]

        if not track_ids:
            await callback.answer(t(lang, "no_alternatives"), show_alert=True)
            return

        total = len(track_ids)
        total_pages = max(1, math.ceil(total / SEARCH_PAGE_SIZE))
        page = max(0, min(page, total_pages - 1))
        slice_ids = track_ids[page * SEARCH_PAGE_SIZE : (page + 1) * SEARCH_PAGE_SIZE]
        page_tracks = await get_tracks_by_ids(session, slice_ids)

    await callback.answer()
    await callback.message.edit_text(
        t(lang, "text_search_header", page=page + 1, total_pages=total_pages, total=total),
        reply_markup=text_search_keyboard(
            page_tracks,
            page=page,
            total_pages=total_pages,
            req_id=req_id,
        ),
        parse_mode="HTML",
    )


@router.callback_query(F.data == "sub:check")
async def cb_check_subscription(callback: CallbackQuery, lang: str = "uz") -> None:
    if not callback.from_user or not callback.bot:
        return
    missing = await find_missing_channels(callback.bot, callback.from_user.id)
    if missing:
        await callback.answer(t(lang, "subscribe_still_missing"), show_alert=True)
        if callback.message:
            await callback.message.edit_reply_markup(reply_markup=subscription_keyboard(missing, lang))
        return
    await callback.answer(t(lang, "subscribe_ok"), show_alert=True)
    if callback.message:
        await callback.message.edit_text(t(lang, "subscribe_ok"))


@router.callback_query(F.data.startswith("pick:"))
async def cb_pick_search_track(
    callback: CallbackQuery,
    settings: Settings,
    lang: str = "uz",
) -> None:
    if not callback.data or not callback.message or not callback.bot:
        return
    track_id_str = callback.data.split(":", 1)[1]
    if not track_id_str.isdigit():
        return
    async with get_session() as session:
        track = await get_track_by_id(session, int(track_id_str))
    if not track:
        await callback.answer(t(lang, "not_found"), show_alert=True)
        return
    await callback.answer()
    await deliver_track_result(
        callback.bot,
        chat_id=callback.message.chat.id,
        status_message_id=callback.message.message_id,
        track=track,
        lang=lang,
        enable_mp3=settings.enable_mp3_download,
    )


@router.callback_query(F.data.startswith("mp3:"))
async def cb_download_mp3(
    callback: CallbackQuery,
    settings: Settings,
    arq_pool: ArqRedis,
    lang: str = "uz",
) -> None:
    if not callback.data or not callback.message:
        return
    if not settings.enable_mp3_download:
        await callback.answer(t(lang, "mp3_disabled"), show_alert=True)
        return

    track_id_str = callback.data.split(":", 1)[1]
    if not track_id_str.isdigit():
        return
    track_id = int(track_id_str)

    async with get_session() as session:
        track = await get_track_by_id(session, track_id)

    if not track:
        await callback.answer(t(lang, "mp3_failed"), show_alert=True)
        return

    if track.tg_file_id:
        await callback.answer()
        await callback.message.answer_audio(
            audio=track.tg_file_id,
            title=track.title,
            performer=track.artist,
        )
        return

    await callback.answer(t(lang, "mp3_downloading"))
    status_msg = await callback.message.answer(t(lang, "mp3_downloading"))
    await arq_pool.enqueue_job(
        "download_and_send_mp3",
        track_id=track.id,
        chat_id=callback.message.chat.id,
        status_message_id=status_msg.message_id,
        lang=lang,
    )


@router.callback_query(F.data.startswith("lyr:"))
async def cb_show_lyrics(callback: CallbackQuery, lang: str = "uz") -> None:
    if not callback.data or not callback.message:
        return
    track_id_str = callback.data.split(":", 1)[1]
    if not track_id_str.isdigit():
        return

    async with get_session() as session:
        track = await get_track_by_id(session, int(track_id_str))

    if not track or (not track.lyrics_snippet and not track.lyrics_url):
        await callback.answer(t(lang, "lyrics_missing"), show_alert=True)
        return

    await callback.answer()
    parts = [f"📝 <b>{escape(track.artist)} — {escape(track.title)}</b>\n"]
    if track.lyrics_snippet:
        parts.append(escape(track.lyrics_snippet[:3500]))
    if track.lyrics_url:
        parts.append(f"\n🔗 <a href=\"{escape(track.lyrics_url)}\">Genius / Lyrics</a>")
    await callback.message.answer("\n".join(parts), parse_mode="HTML")


@router.callback_query(F.data.startswith("conf:"))
async def cb_confirm_track(
    callback: CallbackQuery,
    settings: Settings,
    lang: str = "uz",
) -> None:
    if not callback.data or not callback.message:
        return
    parts = callback.data.split(":")
    if len(parts) < 2 or not parts[1].isdigit():
        return
    req_id = int(parts[1])

    async with get_session() as session:
        req = await get_request_by_id(session, req_id)
        if not req or not req.track:
            await callback.answer()
            return
        if req.url_hash:
            await set_cached_url(
                session,
                req.url_hash,
                req.track.id,
                confidence=max(req.confidence or 0.7, 0.75),
                canonical_url=req.url,
            )
        track = req.track

    kb = track_result_keyboard(
        track,
        lang,
        request_id=req_id,
        has_alternatives=bool(req.alternatives_json),
        low_confidence=False,
        enable_mp3=settings.enable_mp3_download,
    )
    caption = format_track_caption(track, lang, confidence=req.confidence, low_confidence=False)
    try:
        if callback.message.photo:
            await callback.message.edit_caption(caption=caption, reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(text=caption, reply_markup=kb, parse_mode="HTML")
    except Exception:
        pass
    await callback.answer("✅")


@router.callback_query(F.data.startswith("alt:"))
async def cb_next_alternative(
    callback: CallbackQuery,
    settings: Settings,
    lang: str = "uz",
) -> None:
    if not callback.data or not callback.message or not callback.bot:
        return
    parts = callback.data.split(":")
    if len(parts) != 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return

    req_id = int(parts[1])
    idx = int(parts[2])

    async with get_session() as session:
        req = await get_request_by_id(session, req_id)
        if not req or not req.alternatives_json or idx >= len(req.alternatives_json):
            await callback.answer(t(lang, "no_alternatives"), show_alert=True)
            return

        alt_data = req.alternatives_json[idx]
        alt = TrackResult.from_dict(alt_data)
        track = await upsert_track(
            session,
            title=alt.title,
            artist=alt.artist,
            album=alt.album,
            year=alt.year,
            isrc=alt.isrc,
            spotify_url=alt.links.get("spotify"),
            youtube_url=alt.links.get("youtube"),
            apple_url=alt.links.get("apple"),
            deezer_url=alt.links.get("deezer"),
            cover_url=alt.cover_url,
            lyrics_snippet=alt.lyrics_snippet,
            lyrics_url=alt.lyrics_url,
        )
        await update_request(
            session,
            req.id,
            track_id=track.id,
            confidence=alt.confidence,
            method=alt.method,
        )
        next_idx = idx + 1
        has_more = next_idx < len(req.alternatives_json)

    await callback.answer()
    kb = track_result_keyboard(
        track,
        lang,
        request_id=req_id,
        alt_index=next_idx,
        has_alternatives=has_more,
        low_confidence=False,
        enable_mp3=settings.enable_mp3_download,
    )
    caption = format_track_caption(track, lang, confidence=alt.confidence, low_confidence=False)
    try:
        if callback.message.photo:
            await callback.message.edit_caption(caption=caption, reply_markup=kb, parse_mode="HTML")
        else:
            await callback.message.edit_text(text=caption, reply_markup=kb, parse_mode="HTML")
    except Exception:
        await callback.message.answer(caption, reply_markup=kb, parse_mode="HTML")
