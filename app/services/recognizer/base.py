"""Base classes and data models for music recognizers."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class TrackResult:
    """Normalized track identification result."""

    title: str
    artist: str
    album: str | None = None
    year: int | None = None
    isrc: str | None = None
    confidence: float = 0.0
    provider: str = "unknown"
    method: str = "fingerprint"  # metadata | fingerprint | lyrics | manual
    links: dict[str, str] = field(default_factory=dict)
    cover_url: str | None = None
    lyrics_snippet: str | None = None
    lyrics_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "artist": self.artist,
            "album": self.album,
            "year": self.year,
            "isrc": self.isrc,
            "confidence": self.confidence,
            "provider": self.provider,
            "method": self.method,
            "links": dict(self.links),
            "cover_url": self.cover_url,
            "lyrics_snippet": self.lyrics_snippet,
            "lyrics_url": self.lyrics_url,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TrackResult":
        return cls(
            title=data["title"],
            artist=data["artist"],
            album=data.get("album"),
            year=data.get("year"),
            isrc=data.get("isrc"),
            confidence=float(data.get("confidence", 0.0)),
            provider=data.get("provider", "unknown"),
            method=data.get("method", "fingerprint"),
            links=dict(data.get("links") or {}),
            cover_url=data.get("cover_url"),
            lyrics_snippet=data.get("lyrics_snippet"),
            lyrics_url=data.get("lyrics_url"),
        )


class Recognizer(ABC):
    """Abstract interface for audio fingerprint recognizers."""

    name: str = "base"

    @abstractmethod
    async def recognize(self, wav_path: str) -> TrackResult | None:
        """Identify track from a WAV audio clip."""
