"""Tests for async SQLAlchemy repository against in-memory SQLite."""

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.models import Base
from app.db.repo import (
    add_channel,
    create_request,
    get_cached_url,
    get_dashboard_stats,
    get_tracks_by_ids,
    list_active_channels,
    search_tracks_by_lyrics_local,
    set_cached_url,
    toggle_channel,
    update_request,
    upsert_track,
    upsert_user,
)
from app.db.seed import seed_initial_tracks


@pytest.mark.asyncio
async def test_repo_crud_and_local_lyrics_search():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        user, created = await upsert_user(session, user_id=1001, username="ali", first_name="Ali")
        assert created is True
        assert user.lang == "uz"

        track = await upsert_track(
            session,
            title="Chiroylisan",
            artist="Konsta",
            lyrics_snippet="tunlari osmon yulduzlarga to'la chiroylisan",
        )
        # Dedup check
        track_same = await upsert_track(
            session,
            title="chiroylisan",
            artist="KONSTA",
            youtube_url="https://youtube.com/watch?v=xyz",
        )
        assert track_same.id == track.id
        assert track_same.youtube_url == "https://youtube.com/watch?v=xyz"

        # Local lyrics search
        hits = await search_tracks_by_lyrics_local(session, "osmon yulduzlarga chiroylisan")
        assert len(hits) == 1
        assert hits[0].id == track.id

        # Request + URL Cache
        req = await create_request(
            session,
            user_id=user.id,
            source="instagram",
            url="https://instagram.com/reel/123",
            url_hash="hash123",
        )
        await update_request(
            session,
            req.id,
            status="done",
            method="fingerprint",
            track_id=track.id,
            confidence=0.91,
            duration_ms=1200,
        )
        await set_cached_url(session, "hash123", track.id, 0.91, "https://instagram.com/reel/123")
        cached = await get_cached_url(session, "hash123")
        assert cached is not None
        assert cached.track.title == "Chiroylisan"

        # Channels
        ch = await add_channel(session, chat_id=-100999, title="Tingla News", link="https://t.me/tingla")
        assert len(await list_active_channels(session)) == 1
        await toggle_channel(session, ch.id)
        assert len(await list_active_channels(session)) == 0

        # Dashboard stats
        stats = await get_dashboard_stats(session)
        assert stats["total_users"] == 1
        assert stats["done_requests"] == 1
        assert stats["success_rate"] == 100.0

    await engine.dispose()


@pytest.mark.asyncio
async def test_seed_initial_tracks_and_ordered_fetch():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        inserted = await seed_initial_tracks(session)
        assert inserted == 15
        # Idempotent second call
        assert await seed_initial_tracks(session) == 0

        ordered = await get_tracks_by_ids(session, [10, 2, 5])
        assert [t.id for t in ordered] == [10, 2, 5]

    await engine.dispose()
