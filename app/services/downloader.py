"""Async yt-dlp media downloader with metadata pre-check, duration guard, and cleanup."""

import asyncio
from dataclasses import dataclass
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError as YtDlpDownloadError, download_range_func

from app.services.audio import normalize_to_wav


class MediaDownloadError(Exception):
    """Base error for media downloads."""


class PrivateMediaError(MediaDownloadError):
    """Video requires login/cookies or is private."""


class MediaUnavailableError(MediaDownloadError):
    """Video deleted, region-blocked, or unavailable."""


class VideoTooLongError(MediaDownloadError):
    """Video exceeds configured maximum duration."""


@dataclass(slots=True)
class DownloadResult:
    """Result of bounded audio extraction from a media URL."""

    wav_path: str
    temp_dir: str
    title: str | None = None
    meta_track: str | None = None
    meta_artist: str | None = None
    meta_album: str | None = None
    duration_sec: int | None = None
    thumbnail_url: str | None = None

    def cleanup(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)


def _classify_ytdlp_error(exc: Exception) -> MediaDownloadError:
    msg = str(exc).lower()
    if any(k in msg for k in ("private", "login", "cookies", "sign in", "authentication")):
        return PrivateMediaError(str(exc))
    if any(k in msg for k in ("unavailable", "removed", "not available", "404", "blocked", "geo")):
        return MediaUnavailableError(str(exc))
    return MediaDownloadError(str(exc))


def _base_opts(
    cookies_file: str = "",
    proxy: str = "",
    max_bytes: int = 80 * 1024 * 1024,
) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 15,
        "retries": 2,
        "max_filesize": max_bytes,
    }
    if cookies_file and Path(cookies_file).is_file():
        opts["cookiefile"] = cookies_file
    if proxy:
        opts["proxy"] = proxy
    return opts


async def download_audio_for_recognition(
    url: str,
    *,
    max_media_duration_sec: int = 900,
    extract_max_seconds: int = 90,
    max_bytes: int = 80 * 1024 * 1024,
    cookies_file: str = "",
    proxy: str = "",
) -> DownloadResult:
    """Pre-check metadata, download bounded audio stream, and normalize to WAV."""
    tmp_dir = tempfile.mkdtemp(prefix="tingla_dl_")

    def _extract_and_download() -> tuple[str, dict[str, Any]]:
        info_opts = _base_opts(cookies_file=cookies_file, proxy=proxy, max_bytes=max_bytes)
        with yt_dlp.YoutubeDL(info_opts) as ydl:
            info = ydl.extract_info(url, download=False)

        if not info:
            raise MediaUnavailableError("Empty metadata from extractor")
        if info.get("is_live"):
            raise VideoTooLongError("Live streams are not supported")

        duration = info.get("duration")
        if duration and float(duration) > max_media_duration_sec:
            raise VideoTooLongError(f"Duration {duration}s exceeds limit {max_media_duration_sec}s")

        dl_opts = {
            **_base_opts(cookies_file=cookies_file, proxy=proxy, max_bytes=max_bytes),
            "format": "bestaudio/best",
            "outtmpl": os.path.join(tmp_dir, "raw.%(ext)s"),
            "download_ranges": download_range_func(None, [(0, extract_max_seconds)]),
            "force_keyframes_at_cuts": False,
        }
        with yt_dlp.YoutubeDL(dl_opts) as ydl:
            dl_info = ydl.extract_info(url, download=True)

        files = [f for f in os.listdir(tmp_dir) if f.startswith("raw.")]
        if not files:
            raise MediaDownloadError("Downloaded audio file not found")
        raw_path = os.path.join(tmp_dir, files[0])
        return raw_path, (dl_info or info)

    try:
        raw_path, info = await asyncio.to_thread(_extract_and_download)
        wav_path = os.path.join(tmp_dir, "normalized.wav")
        await normalize_to_wav(raw_path, wav_path, max_seconds=extract_max_seconds)
        return DownloadResult(
            wav_path=wav_path,
            temp_dir=tmp_dir,
            title=info.get("title"),
            meta_track=info.get("track"),
            meta_artist=info.get("artist") or info.get("creator"),
            meta_album=info.get("album"),
            duration_sec=int(info["duration"]) if info.get("duration") else None,
            thumbnail_url=info.get("thumbnail"),
        )
    except MediaDownloadError:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    except YtDlpDownloadError as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise _classify_ytdlp_error(exc) from exc
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise _classify_ytdlp_error(exc) from exc


async def download_mp3(
    target: str,
    *,
    is_search: bool = False,
    max_bytes: int = 48 * 1024 * 1024,
    cookies_file: str = "",
    proxy: str = "",
) -> tuple[str, str]:
    """Download an MP3 file (under 50MB Bot API upload limit). Returns (mp3_path, temp_dir)."""
    tmp_dir = tempfile.mkdtemp(prefix="tingla_mp3_")
    query = f"ytsearch1:{target}" if is_search else target

    def _run() -> str:
        opts = {
            **_base_opts(cookies_file=cookies_file, proxy=proxy, max_bytes=max_bytes),
            "format": "bestaudio/best",
            "outtmpl": os.path.join(tmp_dir, "audio.%(ext)s"),
            "postprocessors": [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": "mp3",
                    "preferredquality": "192",
                }
            ],
        }
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(query, download=True)

        mp3s = [f for f in os.listdir(tmp_dir) if f.endswith(".mp3")]
        if not mp3s:
            raise MediaDownloadError("MP3 conversion failed")
        mp3_path = os.path.join(tmp_dir, mp3s[0])
        if os.path.getsize(mp3_path) > max_bytes:
            raise MediaDownloadError("MP3 file exceeds Telegram upload size limit")
        return mp3_path

    try:
        mp3_path = await asyncio.to_thread(_run)
        return mp3_path, tmp_dir
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if isinstance(exc, MediaDownloadError):
            raise
        raise _classify_ytdlp_error(exc) from exc
