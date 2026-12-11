"""End-to-end music recognition pipeline with multi-chunk fingerprinting and ASR fallback."""

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import tempfile

from sqlalchemy.ext.asyncio import AsyncSession
import structlog

from app.config import Settings
from app.services.asr import transcribe_audio
from app.services.audio import split_into_chunks
from app.services.lyrics_search import search_by_lyrics
from app.services.metadata import enrich_track_metadata
from app.services.recognizer.acrcloud import ACRCloudRecognizer
from app.services.recognizer.audd import AudDRecognizer
from app.services.recognizer.base import Recognizer, TrackResult
from app.services.recognizer.shazam import ShazamRecognizer

logger = structlog.get_logger(__name__)


@dataclass(slots=True)
class IdentificationOutput:
    """Pipeline outcome containing primary match and candidate alternatives."""

    best: TrackResult | None = None
    alternatives: list[TrackResult] = field(default_factory=list)
    transcribed_text: str = ""


def build_recognizers(settings: Settings) -> list[Recognizer]:
    """Instantiate configured fingerprint recognizers in priority order."""
    recognizers: list[Recognizer] = []
    if settings.has_acrcloud:
        recognizers.append(
            ACRCloudRecognizer(
                host=settings.acrcloud_host,
                access_key=settings.acrcloud_access_key,
                access_secret=settings.acrcloud_access_secret,
            )
        )
    if settings.has_audd:
        recognizers.append(AudDRecognizer(api_token=settings.audd_api_token))
    if settings.enable_shazam:
        recognizers.append(ShazamRecognizer())
    return recognizers


async def identify_audio(
    wav_path: str,
    settings: Settings,
    *,
    session: AsyncSession | None = None,
    meta_track: str | None = None,
    meta_artist: str | None = None,
    meta_album: str | None = None,
    recognizers: list[Recognizer] | None = None,
) -> IdentificationOutput:
    """Identify song via metadata hints -> chunked fingerprinting -> ASR + lyrics search."""
    candidates: list[TrackResult] = []
    seen_keys: set[tuple[str, str]] = set()

    def _add_candidate(tr: TrackResult | None) -> None:
        if not tr or not tr.title or not tr.artist:
            return
        key = (tr.title.strip().lower(), tr.artist.strip().lower())
        if key not in seen_keys:
            seen_keys.add(key)
            candidates.append(tr)

    # 1. Fast metadata check (TikTok / YouTube music tags)
    if meta_track and meta_artist:
        meta_result = TrackResult(
            title=meta_track.strip(),
            artist=meta_artist.strip(),
            album=meta_album.strip() if meta_album else None,
            confidence=0.92,
            provider="platform_metadata",
            method="metadata",
        )
        _add_candidate(meta_result)

    # If metadata already looks solid, enrich & still keep going only if confidence < threshold
    if candidates and candidates[0].confidence >= 0.9:
        best = await enrich_track_metadata(candidates[0], settings)
        return IdentificationOutput(best=best, alternatives=[])

    # 2. Split into 20s chunks (start / middle / end) and run fingerprint recognizers
    chunk_dir = tempfile.mkdtemp(prefix="tingla_chunks_")
    try:
        chunks = await split_into_chunks(wav_path, chunk_dir, chunk_seconds=20)
        recs = recognizers if recognizers is not None else build_recognizers(settings)

        for chunk_path in chunks:
            for rec in recs:
                res = await rec.recognize(chunk_path)
                _add_candidate(res)
                if res and res.confidence >= max(settings.confidence_threshold, 0.75):
                    enriched_best = await enrich_track_metadata(res, settings)
                    alts = [
                        await enrich_track_metadata(c, settings)
                        for c in candidates
                        if (c.title.lower(), c.artist.lower())
                        != (enriched_best.title.lower(), enriched_best.artist.lower())
                    ][:4]
                    return IdentificationOutput(best=enriched_best, alternatives=alts)
    finally:
        shutil.rmtree(chunk_dir, ignore_errors=True)

    # 3. Fallback: ASR (Whisper) -> Lyrics search (local DB + Genius + Musixmatch)
    transcribed = ""
    if not candidates or max(c.confidence for c in candidates) < settings.confidence_threshold:
        # Try auto language first, then Uzbek hint if empty/short
        transcribed = await transcribe_audio(wav_path, settings)
        if not transcribed and settings.asr_provider != "disabled":
            transcribed = await transcribe_audio(wav_path, settings, language="uz")

        if transcribed:
            lyric_hits = await search_by_lyrics(transcribed, settings, session=session)
            for hit in lyric_hits:
                _add_candidate(hit)

    if not candidates:
        return IdentificationOutput(best=None, alternatives=[], transcribed_text=transcribed)

    # Rank by confidence descending
    candidates.sort(key=lambda c: c.confidence, reverse=True)
    best = await enrich_track_metadata(candidates[0], settings)
    alts = [await enrich_track_metadata(c, settings) for c in candidates[1:5]]
    return IdentificationOutput(best=best, alternatives=alts, transcribed_text=transcribed)
