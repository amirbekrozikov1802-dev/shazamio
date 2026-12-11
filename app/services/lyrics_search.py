"""Lyrics-based track search across local DB, Genius, and Musixmatch."""

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.config import Settings
from app.db.repo import search_tracks_by_lyrics_local
from app.services.recognizer.base import TrackResult

logger = structlog.get_logger(__name__)


async def search_by_lyrics(
    text: str,
    settings: Settings,
    session: AsyncSession | None = None,
) -> list[TrackResult]:
    """Find candidate tracks matching transcribed lyrics."""
    clean = " ".join(text.split())
    if len(clean.split()) < 4:
        return []

    results: list[TrackResult] = []
    seen: set[tuple[str, str]] = set()

    # 1. Local curated database (great for Uzbek tracks added in Admin Panel)
    if session is not None:
        local_tracks = await search_tracks_by_lyrics_local(session, clean, limit=3)
        for t in local_tracks:
            key = (t.title.lower(), t.artist.lower())
            if key in seen:
                continue
            seen.add(key)
            links: dict[str, str] = {}
            if t.spotify_url:
                links["spotify"] = t.spotify_url
            if t.youtube_url:
                links["youtube"] = t.youtube_url
            if t.apple_url:
                links["apple"] = t.apple_url
            if t.deezer_url:
                links["deezer"] = t.deezer_url
            results.append(
                TrackResult(
                    title=t.title,
                    artist=t.artist,
                    album=t.album,
                    year=t.year,
                    isrc=t.isrc,
                    confidence=0.72,
                    provider="local_lyrics",
                    method="lyrics",
                    links=links,
                    cover_url=t.cover_url,
                    lyrics_snippet=t.lyrics_snippet,
                    lyrics_url=t.lyrics_url,
                )
            )

    # 2. Genius API
    if settings.genius_api_token:
        genius_hits = await _search_genius(clean, settings.genius_api_token)
        for hit in genius_hits:
            key = (hit.title.lower(), hit.artist.lower())
            if key not in seen:
                seen.add(key)
                results.append(hit)

    # 3. Musixmatch API
    if settings.musixmatch_api_key:
        mxm_hits = await _search_musixmatch(clean, settings.musixmatch_api_key)
        for hit in mxm_hits:
            key = (hit.title.lower(), hit.artist.lower())
            if key not in seen:
                seen.add(key)
                results.append(hit)

    return results[:5]


async def _search_genius(query: str, token: str) -> list[TrackResult]:
    snippet = " ".join(query.split()[:12])
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                "https://api.genius.com/search",
                headers={"Authorization": f"Bearer {token}"},
                params={"q": snippet},
            )
            resp.raise_for_status()
            hits = resp.json().get("response", {}).get("hits") or []
    except Exception as exc:
        logger.warning("genius_search_failed", error=str(exc))
        return []

    out: list[TrackResult] = []
    for item in hits[:3]:
        res = item.get("result") or {}
        title = res.get("title")
        artist = (res.get("primary_artist") or {}).get("name")
        if not title or not artist:
            continue
        out.append(
            TrackResult(
                title=title,
                artist=artist,
                confidence=0.58,
                provider="genius",
                method="lyrics",
                cover_url=res.get("song_art_image_thumbnail_url"),
                lyrics_url=res.get("url"),
                lyrics_snippet=snippet,
            )
        )
    return out


async def _search_musixmatch(query: str, api_key: str) -> list[TrackResult]:
    snippet = " ".join(query.split()[:12])
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                "https://api.musixmatch.com/ws/1.1/track.search",
                params={
                    "apikey": api_key,
                    "q_lyrics": snippet,
                    "page_size": 3,
                    "s_track_rating": "desc",
                },
            )
            resp.raise_for_status()
            track_list = (
                resp.json()
                .get("message", {})
                .get("body", {})
                .get("track_list")
                or []
            )
    except Exception as exc:
        logger.warning("musixmatch_search_failed", error=str(exc))
        return []

    out: list[TrackResult] = []
    for item in track_list:
        tr = item.get("track") or {}
        title = tr.get("track_name")
        artist = tr.get("artist_name")
        if not title or not artist:
            continue
        out.append(
            TrackResult(
                title=title,
                artist=artist,
                album=tr.get("album_name"),
                confidence=0.58,
                provider="musixmatch",
                method="lyrics",
                lyrics_url=tr.get("track_share_url"),
                lyrics_snippet=snippet,
            )
        )
    return out
