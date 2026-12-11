"""AudD audio fingerprint recognizer."""

from pathlib import Path
from typing import Any

import httpx
import structlog

from app.services.recognizer.base import Recognizer, TrackResult

logger = structlog.get_logger(__name__)


class AudDRecognizer(Recognizer):
    """AudD API client (https://api.audd.io/)."""

    name = "audd"
    API_URL = "https://api.audd.io/"

    def __init__(self, api_token: str) -> None:
        self.api_token = api_token.strip()

    async def recognize(self, wav_path: str) -> TrackResult | None:
        audio_bytes = Path(wav_path).read_bytes()
        if not audio_bytes:
            return None

        data = {
            "api_token": self.api_token,
            "return": "apple_music,spotify,deezer",
        }
        files = {"file": ("sample.wav", audio_bytes, "audio/wav")}

        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                resp = await client.post(self.API_URL, data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            logger.warning("audd_request_failed", error=str(exc))
            return None

        return self.parse_response(payload)

    @classmethod
    def parse_response(cls, payload: dict[str, Any]) -> TrackResult | None:
        if payload.get("status") != "success":
            return None
        result = payload.get("result")
        if not result or not isinstance(result, dict):
            return None

        title = result.get("title")
        artist = result.get("artist")
        if not title or not artist:
            return None

        links: dict[str, str] = {}
        spotify = result.get("spotify") or {}
        if spotify.get("external_urls", {}).get("spotify"):
            links["spotify"] = spotify["external_urls"]["spotify"]
        apple = result.get("apple_music") or {}
        if apple.get("url"):
            links["apple"] = apple["url"]
        deezer = result.get("deezer") or {}
        if deezer.get("link"):
            links["deezer"] = deezer["link"]
        if result.get("song_link"):
            links["song_link"] = result["song_link"]

        cover_url = None
        album_images = spotify.get("album", {}).get("images") or []
        if album_images:
            cover_url = album_images[0].get("url")
        elif deezer.get("album", {}).get("cover_big"):
            cover_url = deezer["album"]["cover_big"]

        release_date = result.get("release_date") or ""
        year = int(release_date[:4]) if len(release_date) >= 4 and release_date[:4].isdigit() else None

        return TrackResult(
            title=title,
            artist=artist,
            album=result.get("album"),
            year=year,
            isrc=spotify.get("external_ids", {}).get("isrc"),
            confidence=0.88,
            provider=cls.name,
            method="fingerprint",
            links=links,
            cover_url=cover_url,
        )
