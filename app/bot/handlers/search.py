"""Text song search handler (by title / artist) with 5-per-page pagination."""

import math

from aiogram import F, Router
from aiogram.types import Message

from app.bot.i18n import t
from app.bot.keyboards import text_search_keyboard
from app.config import Settings
from app.db.models import Track, User
from app.db.repo import create_request, list_tracks, update_request, upsert_track
from app.db.session import get_session
from app.services.cache import RedisService
from app.services.metadata import search_tracks_by_query

router = Router(name="search")

SEARCH_PAGE_SIZE = 5
SEARCH_MAX_RESULTS = 15  # up to 3 pages of 5 tracks (at least 2 pages = 10+)


@router.message(F.text & ~F.text.startswith("/"))
async def handle_text_search(
    message: Message,
    db_user: User,
    lang: str,
    settings: Settings,
    redis_service: RedisService,
) -> None:
    query = (message.text or "").strip()
    if len(query) < 2:
        return

    status_msg = await message.answer(t(lang, "searching"))

    saved_tracks: list[Track] = []
    async with get_session() as session:
        local_matches, _ = await list_tracks(session, query=query, limit=SEARCH_MAX_RESULTS)
        saved_tracks.extend(local_matches)

        if len(saved_tracks) < SEARCH_MAX_RESULTS:
            remote_matches = await search_tracks_by_query(
                query, limit=SEARCH_MAX_RESULTS - len(saved_tracks)
            )
            existing_keys = {(tr.title.lower(), tr.artist.lower()) for tr in saved_tracks}
            for item in remote_matches:
                key = (item.title.lower(), item.artist.lower())
                if key in existing_keys:
                    continue
                existing_keys.add(key)
                tr = await upsert_track(
                    session,
                    title=item.title,
                    artist=item.artist,
                    album=item.album,
                    year=item.year,
                    isrc=item.isrc,
                    spotify_url=item.links.get("spotify"),
                    youtube_url=item.links.get("youtube"),
                    apple_url=item.links.get("apple"),
                    deezer_url=item.links.get("deezer"),
                    cover_url=item.cover_url,
                )
                saved_tracks.append(tr)

        saved_tracks = saved_tracks[:SEARCH_MAX_RESULTS]
        track_ids = [tr.id for tr in saved_tracks]

        req = await create_request(
            session,
            user_id=db_user.id,
            source="text",
            url=query[:255],
            status="done" if saved_tracks else "not_found",
        )
        if saved_tracks:
            await update_request(
                session,
                req.id,
                status="done",
                method="manual",
                track_id=saved_tracks[0].id,
                confidence=0.8,
                alternatives_json=[{"id": tid} for tid in track_ids],
            )

    if not saved_tracks:
        await status_msg.edit_text(t(lang, "text_search_empty", query=query))
        return

    await redis_service.set_search_results(req.id, track_ids)
    total = len(saved_tracks)
    total_pages = max(1, math.ceil(total / SEARCH_PAGE_SIZE))
    page_tracks = saved_tracks[:SEARCH_PAGE_SIZE]

    await status_msg.edit_text(
        t(lang, "text_search_header", page=1, total_pages=total_pages, total=total),
        reply_markup=text_search_keyboard(
            page_tracks,
            page=0,
            total_pages=total_pages,
            req_id=req.id,
        ),
        parse_mode="HTML",
    )
