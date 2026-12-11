"""SQLAlchemy 2.0 ORM models for Tingla Bot & Admin Panel."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


# Use BigInteger on PostgreSQL and Integer on SQLite (for seamless pytest in-memory testing)
BigIntPK = BigInteger().with_variant(Integer, "sqlite")
JSONVariant = JSON().with_variant(JSONB, "postgresql")


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base ORM class."""


class User(Base):
    """Telegram user account."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    username: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    first_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    lang: Mapped[str] = mapped_column(String(8), default="uz", server_default="uz")
    is_premium: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    daily_limit: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    referrer_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
    last_active: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, server_default=func.now()
    )
    is_banned: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")

    requests: Mapped[list["RecognitionRequest"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Track(Base):
    """Recognized or manually curated music track."""

    __tablename__ = "tracks"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    artist: Mapped[str] = mapped_column(String(512), nullable=False, index=True)
    album: Mapped[str | None] = mapped_column(String(512), nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    isrc: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    spotify_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    youtube_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    apple_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    deezer_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    tg_file_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    lyrics_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    lyrics_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )

    __table_args__ = (Index("ix_tracks_title_artist", "title", "artist"),)


class RecognitionRequest(Base):
    """Log of every user recognition/search request."""

    __tablename__ = "requests"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True)
    method: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    track_id: Mapped[int | None] = mapped_column(
        BigIntPK, ForeignKey("tracks.id", ondelete="SET NULL"), nullable=True
    )
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    alternatives_json: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONVariant, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now(), index=True
    )

    user: Mapped["User"] = relationship(back_populates="requests")
    track: Mapped["Track | None"] = relationship()


class UrlCache(Base):
    """Canonical URL hash -> Track mapping for instant repeat lookups."""

    __tablename__ = "url_cache"

    url_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    track_id: Mapped[int] = mapped_column(
        BigIntPK, ForeignKey("tracks.id", ondelete="CASCADE"), nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )

    track: Mapped["Track"] = relationship()


class Channel(Base):
    """Mandatory subscription channel managed from Admin Panel."""

    __tablename__ = "channels"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    link: Mapped[str] = mapped_column(Text, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, server_default=func.now()
    )
