"""Telegram HTML message formatters for tracks and results."""

from html import escape

from app.bot.i18n import t
from app.db.models import Track
from app.services.recognizer.base import TrackResult


def format_track_caption(
    track: Track | TrackResult,
    lang: str,
    *,
    confidence: float | None = None,
    low_confidence: bool = False,
) -> str:
    """Format track info in safe HTML for Telegram captions/messages."""
    title = escape(track.title)
    artist = escape(track.artist)
    lines = [
        f"🎵 <b>{title}</b>",
        f"👤 {artist}",
    ]

    meta_parts: list[str] = []
    if track.album:
        meta_parts.append(escape(track.album))
    if track.year:
        meta_parts.append(str(track.year))
    if meta_parts:
        lines.append(f"💿 {' • '.join(meta_parts)}")

    if confidence is not None and confidence > 0:
        pct = int(round(min(1.0, max(0.0, confidence)) * 100))
        lines.append(f"🎯 {pct}%")

    if low_confidence:
        lines.append("")
        lines.append(t(lang, "confirm_question"))

    return "\n".join(lines)
