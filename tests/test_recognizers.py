"""Tests for music recognizers and fallback pipeline (all external APIs mocked)."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.config import Settings
from app.services.recognizer.acrcloud import ACRCloudRecognizer
from app.services.recognizer.audd import AudDRecognizer
from app.services.recognizer.base import Recognizer, TrackResult
from app.services.recognizer.pipeline import identify_audio
from app.services.recognizer.shazam import ShazamRecognizer


class FakeRecognizer(Recognizer):
    def __init__(self, name: str, result: TrackResult | None) -> None:
        self.name = name
        self._result = result

    async def recognize(self, wav_path: str) -> TrackResult | None:
        return self._result


def _test_settings() -> Settings:
    return Settings(
        bot_token="123456:TESTTOKEN_ABCDEFGHIJKLMNOP",
        asr_provider="openai",
        openai_api_key="sk-test",
        confidence_threshold=0.6,
    )


def test_acrcloud_parse_and_signature():
    rec = ACRCloudRecognizer("identify-eu-west-1.acrcloud.com", "mykey", "mysecret")
    sig = rec._build_signature("1700000000")
    assert isinstance(sig, str) and len(sig) > 10

    payload = {
        "status": {"code": 0},
        "metadata": {
            "music": [
                {
                    "title": "Yor-Yor",
                    "artists": [{"name": "Sevara Nazarkhan"}],
                    "album": {"name": "Yol Bolsin"},
                    "release_date": "2003-01-01",
                    "score": 92,
                    "external_ids": {"isrc": "UZ1234567890"},
                    "external_metadata": {
                        "spotify": {"track": {"id": "sp123"}},
                        "youtube": {"vid": "yt456"},
                    },
                }
            ]
        },
    }
    res = ACRCloudRecognizer.parse_response(payload)
    assert res is not None
    assert res.title == "Yor-Yor"
    assert res.artist == "Sevara Nazarkhan"
    assert res.year == 2003
    assert res.confidence == pytest.approx(0.92)
    assert res.links["spotify"] == "https://open.spotify.com/track/sp123"
    assert res.links["youtube"] == "https://www.youtube.com/watch?v=yt456"


def test_audd_and_shazam_parsers():
    audd_res = AudDRecognizer.parse_response(
        {
            "status": "success",
            "result": {
                "title": "Blinding Lights",
                "artist": "The Weeknd",
                "album": "After Hours",
                "release_date": "2020-03-20",
                "spotify": {
                    "external_urls": {"spotify": "https://open.spotify.com/track/abc"},
                    "external_ids": {"isrc": "USUG11904206"},
                },
            },
        }
    )
    assert audd_res is not None
    assert audd_res.title == "Blinding Lights"
    assert audd_res.isrc == "USUG11904206"

    shazam_res = ShazamRecognizer.parse_response(
        {
            "track": {
                "title": "Do'ppi Kiydim",
                "subtitle": "Botir Zokirov",
                "url": "https://www.shazam.com/track/123",
                "images": {"coverarthq": "https://img.example/cover.jpg"},
            }
        }
    )
    assert shazam_res is not None
    assert shazam_res.artist == "Botir Zokirov"
    assert shazam_res.cover_url == "https://img.example/cover.jpg"


@pytest.mark.asyncio
async def test_pipeline_metadata_short_circuit():
    settings = _test_settings()
    with patch(
        "app.services.recognizer.pipeline.enrich_track_metadata",
        new=AsyncMock(side_effect=lambda tr, _s: tr),
    ):
        out = await identify_audio(
            "dummy.wav",
            settings,
            meta_track="Tashkent",
            meta_artist="Yalla",
        )
    assert out.best is not None
    assert out.best.method == "metadata"
    assert out.best.title == "Tashkent"


@pytest.mark.asyncio
async def test_pipeline_fingerprint_and_asr_fallback(tmp_path: Path):
    wav = tmp_path / "test.wav"
    wav.write_bytes(b"RIFF" + b"\x00" * 2048)
    settings = _test_settings()

    # Case 1: fingerprint succeeds
    hit = TrackResult(title="Kel", artist="Munisa", confidence=0.85, provider="fake")
    with (
        patch("app.services.recognizer.pipeline.split_into_chunks", new=AsyncMock(return_value=[str(wav)])),
        patch("app.services.recognizer.pipeline.enrich_track_metadata", new=AsyncMock(side_effect=lambda tr, _s: tr)),
    ):
        out = await identify_audio(str(wav), settings, recognizers=[FakeRecognizer("f1", hit)])
    assert out.best is not None
    assert out.best.title == "Kel"

    # Case 2: fingerprint misses -> ASR + lyrics search succeeds
    lyric_hit = TrackResult(title="Ona", artist="Ozodbek", confidence=0.72, method="lyrics", provider="local_lyrics")
    with (
        patch("app.services.recognizer.pipeline.split_into_chunks", new=AsyncMock(return_value=[str(wav)])),
        patch("app.services.recognizer.pipeline.transcribe_audio", new=AsyncMock(return_value="ona yurtim jonim mening")),
        patch("app.services.recognizer.pipeline.search_by_lyrics", new=AsyncMock(return_value=[lyric_hit])),
        patch("app.services.recognizer.pipeline.enrich_track_metadata", new=AsyncMock(side_effect=lambda tr, _s: tr)),
    ):
        out2 = await identify_audio(str(wav), settings, recognizers=[FakeRecognizer("f1", None)])
    assert out2.best is not None
    assert out2.best.method == "lyrics"
    assert out2.best.title == "Ona"
