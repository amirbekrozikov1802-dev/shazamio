"""Shazamio unofficial Shazam recognizer wrapper."""

from typing import Any

import structlog

from app.services.recognizer.base import Recognizer, TrackResult

logger = structlog.get_logger(__name__)


class ShazamRecognizer(Recognizer):
    """Shazamio async recognizer."""

    name = "shazamio"

    async def recognize(self, wav_path: str) -> TrackResult | None:
        try:
            from shazamio import Shazam
        except ImportError:
            logger.warning("shazamio_not_installed")
            return None

        try:
            shazam = Shazam()
            payload = await shazam.recognize(wav_path)
        except Exception as exc:
            logger.warning("shazamio_recognize_failed", error=str(exc))
            return None

        return self.parse_response(payload)

    @classmethod
    def parse_response(cls, payload: dict[str, Any] | None) -> TrackResult | None:
        if not payload or not isinstance(payload, dict):
            return None

        track = payload.get("track")
        if not track or not isinstance(track, dict):
            return None

        title = track.get("title")
        artist = track.get("subtitle")
        if not title or not artist:
            return None

        links: dict[str, str] = {}
        if track.get("url"):
            links["shazam"] = track["url"]

        hub = track.get("hub") or {}
        for provider in hub.get("providers") or []:
            ptype = (provider.get("type") or "").lower()
            actions = provider.get("actions") or []
            for action in actions:
                uri = action.get("uri")
                if uri and uri.startswith("http"):
                    if "spotify" in ptype:
                        links["spotify"] = uri
                    elif "deezer" in ptype:
                        links["deezer"] = uri

        cover_url = (track.get("images") or {}).get("coverarthq") or (
            track.get("images") or {}
        ).get("coverart")

        album = None
        year = None
        for section in track.get("sections") or []:
            if section.get("type") == "SONG":
                for meta in section.get("metadata") or []:
                    mtitle = (meta.get("title") or "").lower()
                    if mtitle == "album":
                        album = meta.get("text")
                    elif mtitle == "released":
                        text = str(meta.get("text") or "")
                        if len(text) >= 4 and text[:4].isdigit():
                            year = int(text[:4])

        isrc = track.get("isrc")

        return TrackResult(
            title=title,
            artist=artist,
            album=album,
            year=year,
            isrc=isrc,
            confidence=0.85,
            provider=cls.name,
            method="fingerprint",
            links=links,
            cover_url=cover_url,
        )
