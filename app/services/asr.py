"""Automatic Speech Recognition (ASR) service for lyrics fallback."""

import asyncio
from pathlib import Path

import httpx
import structlog

from app.config import Settings

logger = structlog.get_logger(__name__)

_local_whisper_model = None


async def transcribe_audio(wav_path: str, settings: Settings, language: str | None = None) -> str:
    """Transcribe speech/singing from WAV audio using configured ASR provider."""
    provider = settings.asr_provider
    if provider == "disabled":
        return ""

    if provider == "openai":
        if not settings.openai_api_key:
            return ""
        return await _transcribe_openai(wav_path, settings.openai_api_key, language=language)

    if provider == "local":
        return await _transcribe_local(wav_path, settings.whisper_local_model, language=language)

    return ""


async def _transcribe_openai(wav_path: str, api_key: str, language: str | None = None) -> str:
    audio_bytes = Path(wav_path).read_bytes()
    if not audio_bytes:
        return ""

    data: dict[str, str] = {"model": "whisper-1", "response_format": "text"}
    if language:
        data["language"] = language

    headers = {"Authorization": f"Bearer {api_key}"}
    files = {"file": ("audio.wav", audio_bytes, "audio/wav")}
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                headers=headers,
                data=data,
                files=files,
            )
            resp.raise_for_status()
            return resp.text.strip()
    except Exception as exc:
        logger.warning("openai_whisper_failed", error=str(exc))
        return ""


async def _transcribe_local(wav_path: str, model_size: str, language: str | None = None) -> str:
    """Lazy-loaded faster-whisper CPU int8 inference."""

    def _run() -> str:
        global _local_whisper_model
        try:
            from faster_whisper import WhisperModel
        except ImportError:
            logger.warning("faster_whisper_not_installed")
            return ""

        if _local_whisper_model is None:
            _local_whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")

        segments, _ = _local_whisper_model.transcribe(
            wav_path,
            language=language,
            vad_filter=True,
            beam_size=3,
        )
        return " ".join(seg.text.strip() for seg in segments if seg.text).strip()

    try:
        return await asyncio.to_thread(_run)
    except Exception as exc:
        logger.warning("local_whisper_failed", error=str(exc))
        return ""
