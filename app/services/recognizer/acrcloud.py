"""ACRCloud audio fingerprint recognizer."""

import base64
import hashlib
import hmac
from pathlib import Path
import time
from typing import Any

import httpx
import structlog

from app.services.recognizer.base import Recognizer, TrackResult

logger = structlog.get_logger(__name__)


def _extract_year(release_date: str | None) -> int | None:
    if not release_date or len(release_date) < 4:
        return None
    try:
        return int(release_date[:4])
    except ValueError:
        return None


class ACRCloudRecognizer(Recognizer):
    """ACRCloud /v1/identify HTTP client."""

    name = "acrcloud"

    def __init__(self, host: str, access_key: str, access_secret: str) -> None:
        self.host = host.strip().removeprefix("https://").removeprefix("http://").rstrip("/")
        self.access_key = access_key.strip()
        self.access_secret = access_secret.strip()

    def _build_signature(self, timestamp: str) -> str:
        string_to_sign = f"POST\n/v1/identify\n{self.access_key}\naudio\n1\n{timestamp}"
        digest = hmac.new(
            self.access_secret.encode("utf-8"),
            string_to_sign.encode("utf-8"),
            hashlib.sha1,
        ).digest()
        return base64.b64encode(digest).decode("utf-8")

    async def recognize(self, wav_path: str) -> TrackResult | None:
        audio_bytes = Path(wav_path).read_bytes()
        if not audio_bytes:
            return None

        timestamp = str(int(time.time()))
        signature = self._build_signature(timestamp)
        url = f"https://{self.host}/v1/identify"

        data = {
            "access_key": self.access_key,
            "sample_bytes": str(len(audio_bytes)),
            "timestamp": timestamp,
            "signature": signature,
            "data_type": "audio",
            "signature_version": "1",
        }
        files = {"sample": ("sample.wav", audio_bytes, "audio/wav")}

        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.post(url, data=data, files=files)
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            logger.warning("acrcloud_request_failed", error=str(exc))
            return None

        return self.parse_response(payload)

    @classmethod
    def parse_response(cls, payload: dict[str, Any]) -> TrackResult | None:
        status = payload.get("status", {})
        if status.get("code") != 0:
            return None

        music_list = payload.get("metadata", {}).get("music") or []
        if not music_list:
            return None

        top = music_list[0]
        artists = ", ".join(a.get("name", "") for a in (top.get("artists") or []) if a.get("name"))
        title = top.get("title") or ""
        if not title or not artists:
            return None

        score = float(top.get("score") or 80) / 100.0
        ext = top.get("external_metadata") or {}
        links: dict[str, str] = {}
        spotify_id = (ext.get("spotify") or {}).get("track", {}).get("id")
        if spotify_id:
            links["spotify"] = f"https://open.spotify.com/track/{spotify_id}"
        yt_vid = (ext.get("youtube") or {}).get("vid")
        if yt_vid:
            links["youtube"] = f"https://www.youtube.com/watch?v={yt_vid}"

        isrc = (top.get("external_ids") or {}).get("isrc")
        album_name = (top.get("album") or {}).get("name")

        return TrackResult(
            title=title,
            artist=artists,
            album=album_name,
            year=_extract_year(top.get("release_date")),
            isrc=isrc,
            confidence=min(1.0, max(0.0, score)),
            provider=cls.name,
            method="fingerprint",
            links=links,
        )
