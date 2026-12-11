"""Metadata enrichment and text song search (iTunes, Deezer, Spotify)."""

import base64
import time
from typing import Any
from urllib.parse import quote_plus

import httpx
import structlog

from app.config import Settings
from app.services.recognizer.base import TrackResult

logger = structlog.get_logger(__name__)

_spotify_token: str | None = None
_spotify_token_expires_at: float = 0.0


async def _get_spotify_token(settings: Settings) -> str | None:
    global _spotify_token, _spotify_token_expires_at
    if not settings.has_spotify:
        return None
    if _spotify_token and time.time() < _spotify_token_expires_at - 30:
        return _spotify_token

    creds = f"{settings.spotify_client_id}:{settings.spotify_client_secret}"
    b64_creds = base64.b64encode(creds.encode("utf-8")).decode("utf-8")
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://accounts.spotify.com/api/token",
                headers={"Authorization": f"Basic {b64_creds}"},
                data={"grant_type": "client_credentials"},
            )
            resp.raise_for_status()
            payload = resp.json()
            _spotify_token = payload["access_token"]
            _spotify_token_expires_at = time.time() + int(payload.get("expires_in", 3600))
            return _spotify_token
    except Exception as exc:
        logger.warning("spotify_token_failed", error=str(exc))
        return None


async def _fetch_itunes_metadata(query: str) -> dict[str, Any] | None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://itunes.apple.com/search",
                params={"term": query, "media": "music", "limit": 1},
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
            return results[0] if results else None
    except Exception:
        return None


async def _fetch_deezer_metadata(query: str) -> dict[str, Any] | None:
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.deezer.com/search",
                params={"q": query, "limit": 1},
            )
            resp.raise_for_status()
            data = resp.json().get("data") or []
            return data[0] if data else None
    except Exception:
        return None


async def _fetch_spotify_metadata(query: str, settings: Settings) -> dict[str, Any] | None:
    token = await _get_spotify_token(settings)
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                "https://api.spotify.com/v1/search",
                headers={"Authorization": f"Bearer {token}"},
                params={"q": query, "type": "track", "limit": 1},
            )
            resp.raise_for_status()
            items = resp.json().get("tracks", {}).get("items") or []
            return items[0] if items else None
    except Exception:
        return None


async def enrich_track_metadata(track: TrackResult, settings: Settings) -> TrackResult:
    """Enrich missing album, year, cover_url, and streaming links from iTunes/Deezer/Spotify."""
    query = f"{track.artist} {track.title}".strip()
    if not query:
        return track

    itunes_data, deezer_data, spotify_data = await _gather_metadata(query, settings)

    if itunes_data:
        track.album = track.album or itunes_data.get("collectionName")
        rel = itunes_data.get("releaseDate") or ""
        if not track.year and len(rel) >= 4 and rel[:4].isdigit():
            track.year = int(rel[:4])
        if itunes_data.get("trackViewUrl") and "apple" not in track.links:
            track.links["apple"] = itunes_data["trackViewUrl"]
        artwork = itunes_data.get("artworkUrl100")
        if artwork and not track.cover_url:
            track.cover_url = artwork.replace("100x100bb", "600x600bb")

    if deezer_data:
        if deezer_data.get("link") and "deezer" not in track.links:
            track.links["deezer"] = deezer_data["link"]
        if not track.cover_url:
            track.cover_url = (deezer_data.get("album") or {}).get("cover_xl") or (
                deezer_data.get("album") or {}
            ).get("cover_big")
        if not track.album:
            track.album = (deezer_data.get("album") or {}).get("title")

    if spotify_data:
        sp_url = (spotify_data.get("external_urls") or {}).get("spotify")
        if sp_url and "spotify" not in track.links:
            track.links["spotify"] = sp_url
        if not track.isrc:
            track.isrc = (spotify_data.get("external_ids") or {}).get("isrc")
        if not track.cover_url:
            images = (spotify_data.get("album") or {}).get("images") or []
            if images:
                track.cover_url = images[0].get("url")
        if not track.album:
            track.album = (spotify_data.get("album") or {}).get("name")
        rel = (spotify_data.get("album") or {}).get("release_date") or ""
        if not track.year and len(rel) >= 4 and rel[:4].isdigit():
            track.year = int(rel[:4])

    # Provide safe search links if direct links are missing
    encoded_q = quote_plus(f"{track.artist} - {track.title}")
    if "youtube" not in track.links:
        track.links["youtube"] = f"https://www.youtube.com/results?search_query={encoded_q}"
    if "spotify" not in track.links:
        track.links["spotify"] = f"https://open.spotify.com/search/{encoded_q}"

    return track


async def _gather_metadata(
    query: str, settings: Settings
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    import asyncio

    return await asyncio.gather(
        _fetch_itunes_metadata(query),
        _fetch_deezer_metadata(query),
        _fetch_spotify_metadata(query, settings),
    )


async def search_tracks_by_query(query: str, limit: int = 10) -> list[TrackResult]:
    """Search songs by title/artist text query using Deezer & iTunes public APIs."""
    results: list[TrackResult] = []
    seen: set[tuple[str, str]] = set()

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            dz_resp = await client.get(
                "https://api.deezer.com/search",
                params={"q": query, "limit": limit},
            )
            if dz_resp.status_code == 200:
                for item in dz_resp.json().get("data") or []:
                    title = item.get("title") or ""
                    artist = (item.get("artist") or {}).get("name") or ""
                    key = (title.lower(), artist.lower())
                    if not title or not artist or key in seen:
                        continue
                    seen.add(key)
                    links: dict[str, str] = {}
                    if item.get("link"):
                        links["deezer"] = item["link"]
                    encoded_q = quote_plus(f"{artist} - {title}")
                    links["youtube"] = f"https://www.youtube.com/results?search_query={encoded_q}"
                    links["spotify"] = f"https://open.spotify.com/search/{encoded_q}"
                    results.append(
                        TrackResult(
                            title=title,
                            artist=artist,
                            album=(item.get("album") or {}).get("title"),
                            confidence=0.8,
                            provider="deezer_search",
                            method="manual",
                            links=links,
                            cover_url=(item.get("album") or {}).get("cover_big"),
                        )
                    )
    except Exception as exc:
        logger.warning("deezer_text_search_failed", error=str(exc))

    if len(results) < limit:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                it_resp = await client.get(
                    "https://itunes.apple.com/search",
                    params={"term": query, "media": "music", "limit": limit},
                )
                if it_resp.status_code == 200:
                    for item in it_resp.json().get("results") or []:
                        title = item.get("trackName") or ""
                        artist = item.get("artistName") or ""
                        key = (title.lower(), artist.lower())
                        if not title or not artist or key in seen:
                            continue
                        seen.add(key)
                        rel = item.get("releaseDate") or ""
                        year = int(rel[:4]) if len(rel) >= 4 and rel[:4].isdigit() else None
                        artwork = item.get("artworkUrl100")
                        cover = artwork.replace("100x100bb", "600x600bb") if artwork else None
                        encoded_q = quote_plus(f"{artist} - {title}")
                        links = {
                            "youtube": f"https://www.youtube.com/results?search_query={encoded_q}",
                            "spotify": f"https://open.spotify.com/search/{encoded_q}",
                        }
                        if item.get("trackViewUrl"):
                            links["apple"] = item["trackViewUrl"]
                        results.append(
                            TrackResult(
                                title=title,
                                artist=artist,
                                album=item.get("collectionName"),
                                year=year,
                                confidence=0.75,
                                provider="itunes_search",
                                method="manual",
                                links=links,
                                cover_url=cover,
                            )
                        )
        except Exception as exc:
            logger.warning("itunes_text_search_failed", error=str(exc))

    return results[:limit]
