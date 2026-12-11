"""Database repository functions for Bot, Worker, and Admin Panel."""

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import Select, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Channel, RecognitionRequest, Track, UrlCache, User, utcnow


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


async def get_user(session: AsyncSession, user_id: int) -> User | None:
    return await session.get(User, user_id)


async def upsert_user(
    session: AsyncSession,
    user_id: int,
    username: str | None = None,
    first_name: str | None = None,
    referrer_id: int | None = None,
    default_daily_limit: int = 10,
) -> tuple[User, bool]:
    """Create or update Telegram user. Returns (user, created)."""
    user = await session.get(User, user_id)
    now = utcnow()
    if user is None:
        valid_ref = referrer_id if referrer_id and referrer_id != user_id else None
        user = User(
            id=user_id,
            username=username,
            first_name=first_name,
            referrer_id=valid_ref,
            daily_limit=default_daily_limit,
            created_at=now,
            last_active=now,
        )
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user, True

    user.username = username
    user.first_name = first_name
    user.last_active = now
    await session.commit()
    return user, False


async def set_user_lang(session: AsyncSession, user_id: int, lang: str) -> None:
    user = await session.get(User, user_id)
    if user:
        user.lang = lang
        await session.commit()


async def set_user_ban(session: AsyncSession, user_id: int, banned: bool) -> User | None:
    user = await session.get(User, user_id)
    if user:
        user.is_banned = banned
        await session.commit()
        await session.refresh(user)
    return user


async def set_user_premium(session: AsyncSession, user_id: int, is_premium: bool) -> User | None:
    user = await session.get(User, user_id)
    if user:
        user.is_premium = is_premium
        await session.commit()
        await session.refresh(user)
    return user


async def set_user_daily_limit(session: AsyncSession, user_id: int, limit: int) -> User | None:
    user = await session.get(User, user_id)
    if user:
        user.daily_limit = max(0, limit)
        await session.commit()
        await session.refresh(user)
    return user


async def list_users(
    session: AsyncSession,
    query: str = "",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[User], int]:
    stmt: Select[tuple[User]] = select(User)
    count_stmt = select(func.count(User.id))
    if query.strip():
        q = query.strip()
        filters = [
            User.username.ilike(f"%{q}%"),
            User.first_name.ilike(f"%{q}%"),
        ]
        if q.isdigit():
            filters.append(User.id == int(q))
        cond = or_(*filters)
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await session.execute(count_stmt)).scalar_one()
    rows = (
        await session.execute(stmt.order_by(User.last_active.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), int(total)


async def list_broadcast_user_ids(session: AsyncSession, segment: str = "all") -> list[int]:
    stmt = select(User.id).where(User.is_banned.is_(False))
    if segment == "premium":
        stmt = stmt.where(User.is_premium.is_(True))
    elif segment == "free":
        stmt = stmt.where(User.is_premium.is_(False))
    rows = (await session.execute(stmt)).scalars().all()
    return list(rows)


# ---------------------------------------------------------------------------
# Tracks
# ---------------------------------------------------------------------------


async def get_track_by_id(session: AsyncSession, track_id: int) -> Track | None:
    return await session.get(Track, track_id)


async def get_tracks_by_ids(session: AsyncSession, track_ids: list[int]) -> list[Track]:
    """Fetch tracks by ID list preserving input order."""
    if not track_ids:
        return []
    rows = (await session.execute(select(Track).where(Track.id.in_(track_ids)))).scalars().all()
    by_id = {t.id: t for t in rows}
    return [by_id[tid] for tid in track_ids if tid in by_id]


async def upsert_track(
    session: AsyncSession,
    *,
    title: str,
    artist: str,
    album: str | None = None,
    year: int | None = None,
    isrc: str | None = None,
    spotify_url: str | None = None,
    youtube_url: str | None = None,
    apple_url: str | None = None,
    deezer_url: str | None = None,
    cover_url: str | None = None,
    lyrics_snippet: str | None = None,
    lyrics_url: str | None = None,
) -> Track:
    """Insert track or merge metadata into an existing matching track."""
    track: Track | None = None
    clean_isrc = isrc.strip().upper() if isrc else None
    if clean_isrc:
        track = (
            await session.execute(select(Track).where(Track.isrc == clean_isrc))
        ).scalar_one_or_none()

    if track is None:
        track = (
            await session.execute(
                select(Track).where(
                    func.lower(Track.title) == title.strip().lower(),
                    func.lower(Track.artist) == artist.strip().lower(),
                )
            )
        ).scalars().first()

    if track is None:
        track = Track(
            title=title.strip()[:512],
            artist=artist.strip()[:512],
            album=album.strip()[:512] if album else None,
            year=year,
            isrc=clean_isrc,
            spotify_url=spotify_url,
            youtube_url=youtube_url,
            apple_url=apple_url,
            deezer_url=deezer_url,
            cover_url=cover_url,
            lyrics_snippet=lyrics_snippet,
            lyrics_url=lyrics_url,
        )
        session.add(track)
        await session.commit()
        await session.refresh(track)
        return track

    # Enrich empty fields only
    track.album = track.album or (album.strip()[:512] if album else None)
    track.year = track.year or year
    track.isrc = track.isrc or clean_isrc
    track.spotify_url = track.spotify_url or spotify_url
    track.youtube_url = track.youtube_url or youtube_url
    track.apple_url = track.apple_url or apple_url
    track.deezer_url = track.deezer_url or deezer_url
    track.cover_url = track.cover_url or cover_url
    track.lyrics_snippet = track.lyrics_snippet or lyrics_snippet
    track.lyrics_url = track.lyrics_url or lyrics_url
    await session.commit()
    await session.refresh(track)
    return track


async def set_track_tg_file_id(session: AsyncSession, track_id: int, file_id: str | None) -> None:
    track = await session.get(Track, track_id)
    if track:
        track.tg_file_id = file_id
        await session.commit()


async def update_track(session: AsyncSession, track_id: int, **fields: Any) -> Track | None:
    track = await session.get(Track, track_id)
    if not track:
        return None
    for key, val in fields.items():
        if hasattr(track, key):
            setattr(track, key, val)
    await session.commit()
    await session.refresh(track)
    return track


async def delete_track(session: AsyncSession, track_id: int) -> bool:
    track = await session.get(Track, track_id)
    if not track:
        return False
    await session.delete(track)
    await session.commit()
    return True


async def list_tracks(
    session: AsyncSession,
    query: str = "",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Track], int]:
    stmt = select(Track)
    count_stmt = select(func.count(Track.id))
    if query.strip():
        q = f"%{query.strip()}%"
        cond = or_(
            Track.title.ilike(q),
            Track.artist.ilike(q),
            Track.isrc.ilike(q),
            Track.lyrics_snippet.ilike(q),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = (await session.execute(count_stmt)).scalar_one()
    rows = (
        await session.execute(stmt.order_by(Track.id.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), int(total)


async def search_tracks_by_lyrics_local(
    session: AsyncSession,
    text: str,
    limit: int = 5,
) -> list[Track]:
    """Search curated tracks in local DB using tokens from transcribed lyrics."""
    words = [w.strip(".,!?;:\"'()[]{}").lower() for w in text.split()]
    keywords = [w for w in words if len(w) >= 4][:6]
    if not keywords:
        return []

    conditions = [Track.lyrics_snippet.ilike(f"%{kw}%") for kw in keywords]
    stmt = (
        select(Track)
        .where(Track.lyrics_snippet.is_not(None))
        .where(or_(*conditions))
        .limit(limit * 3)
    )
    candidates = list((await session.execute(stmt)).scalars().all())
    # Rank by number of keyword matches
    candidates.sort(
        key=lambda t: sum(1 for kw in keywords if kw in (t.lyrics_snippet or "").lower()),
        reverse=True,
    )
    return candidates[:limit]


# ---------------------------------------------------------------------------
# Requests & History
# ---------------------------------------------------------------------------


async def create_request(
    session: AsyncSession,
    *,
    user_id: int,
    source: str,
    url: str | None = None,
    url_hash: str | None = None,
    status: str = "pending",
) -> RecognitionRequest:
    req = RecognitionRequest(
        user_id=user_id,
        source=source,
        url=url,
        url_hash=url_hash,
        status=status,
    )
    session.add(req)
    await session.commit()
    await session.refresh(req)
    return req


async def update_request(
    session: AsyncSession,
    request_id: int,
    *,
    status: str | None = None,
    method: str | None = None,
    track_id: int | None = None,
    confidence: float | None = None,
    alternatives_json: list[dict[str, Any]] | None = None,
    error_message: str | None = None,
    duration_ms: int | None = None,
) -> RecognitionRequest | None:
    req = await session.get(RecognitionRequest, request_id)
    if not req:
        return None
    if status is not None:
        req.status = status
    if method is not None:
        req.method = method
    if track_id is not None:
        req.track_id = track_id
    if confidence is not None:
        req.confidence = confidence
    if alternatives_json is not None:
        req.alternatives_json = alternatives_json
    if error_message is not None:
        req.error_message = error_message[:1000]
    if duration_ms is not None:
        req.duration_ms = duration_ms
    await session.commit()
    await session.refresh(req)
    return req


async def get_request_by_id(session: AsyncSession, request_id: int) -> RecognitionRequest | None:
    stmt = (
        select(RecognitionRequest)
        .options(selectinload(RecognitionRequest.track), selectinload(RecognitionRequest.user))
        .where(RecognitionRequest.id == request_id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def list_requests(
    session: AsyncSession,
    *,
    status: str = "",
    source: str = "",
    method: str = "",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[RecognitionRequest], int]:
    stmt = select(RecognitionRequest).options(
        selectinload(RecognitionRequest.track),
        selectinload(RecognitionRequest.user),
    )
    count_stmt = select(func.count(RecognitionRequest.id))

    filters = []
    if status:
        filters.append(RecognitionRequest.status == status)
    if source:
        filters.append(RecognitionRequest.source == source)
    if method:
        filters.append(RecognitionRequest.method == method)

    if filters:
        stmt = stmt.where(*filters)
        count_stmt = count_stmt.where(*filters)

    total = (await session.execute(count_stmt)).scalar_one()
    rows = (
        await session.execute(stmt.order_by(RecognitionRequest.id.desc()).limit(limit).offset(offset))
    ).scalars().all()
    return list(rows), int(total)


async def list_user_history(
    session: AsyncSession,
    user_id: int,
    limit: int = 10,
) -> list[RecognitionRequest]:
    stmt = (
        select(RecognitionRequest)
        .options(selectinload(RecognitionRequest.track))
        .where(
            RecognitionRequest.user_id == user_id,
            RecognitionRequest.status == "done",
            RecognitionRequest.track_id.is_not(None),
        )
        .order_by(RecognitionRequest.id.desc())
        .limit(limit)
    )
    return list((await session.execute(stmt)).scalars().all())


# ---------------------------------------------------------------------------
# URL Cache
# ---------------------------------------------------------------------------


async def get_cached_url(session: AsyncSession, url_hash: str) -> UrlCache | None:
    stmt = (
        select(UrlCache)
        .options(selectinload(UrlCache.track))
        .where(UrlCache.url_hash == url_hash)
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def set_cached_url(
    session: AsyncSession,
    url_hash: str,
    track_id: int,
    confidence: float,
    canonical_url: str | None = None,
) -> UrlCache:
    entry = await session.get(UrlCache, url_hash)
    if entry is None:
        entry = UrlCache(
            url_hash=url_hash,
            track_id=track_id,
            confidence=confidence,
            canonical_url=canonical_url,
        )
        session.add(entry)
    else:
        entry.track_id = track_id
        entry.confidence = confidence
        if canonical_url:
            entry.canonical_url = canonical_url
        entry.created_at = utcnow()
    await session.commit()
    await session.refresh(entry)
    return entry


async def delete_cached_url(session: AsyncSession, url_hash: str) -> bool:
    res = await session.execute(delete(UrlCache).where(UrlCache.url_hash == url_hash))
    await session.commit()
    return (res.rowcount or 0) > 0


async def list_url_cache(
    session: AsyncSession,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[UrlCache], int]:
    total = (await session.execute(select(func.count(UrlCache.url_hash)))).scalar_one()
    stmt = (
        select(UrlCache)
        .options(selectinload(UrlCache.track))
        .order_by(UrlCache.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = list((await session.execute(stmt)).scalars().all())
    return rows, int(total)


# ---------------------------------------------------------------------------
# Mandatory Subscription Channels
# ---------------------------------------------------------------------------


async def list_active_channels(session: AsyncSession) -> list[Channel]:
    stmt = select(Channel).where(Channel.active.is_(True)).order_by(Channel.id.asc())
    return list((await session.execute(stmt)).scalars().all())


async def list_all_channels(session: AsyncSession) -> list[Channel]:
    stmt = select(Channel).order_by(Channel.id.asc())
    return list((await session.execute(stmt)).scalars().all())


async def add_channel(session: AsyncSession, chat_id: int, title: str, link: str) -> Channel:
    existing = (
        await session.execute(select(Channel).where(Channel.chat_id == chat_id))
    ).scalar_one_or_none()
    if existing:
        existing.title = title
        existing.link = link
        existing.active = True
        await session.commit()
        await session.refresh(existing)
        return existing

    ch = Channel(chat_id=chat_id, title=title, link=link, active=True)
    session.add(ch)
    await session.commit()
    await session.refresh(ch)
    return ch


async def toggle_channel(session: AsyncSession, channel_id: int) -> Channel | None:
    ch = await session.get(Channel, channel_id)
    if ch:
        ch.active = not ch.active
        await session.commit()
        await session.refresh(ch)
    return ch


async def delete_channel(session: AsyncSession, channel_id: int) -> bool:
    ch = await session.get(Channel, channel_id)
    if not ch:
        return False
    await session.delete(ch)
    await session.commit()
    return True


# ---------------------------------------------------------------------------
# Admin Analytics
# ---------------------------------------------------------------------------


async def get_dashboard_stats(session: AsyncSession) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    day_ago = now - timedelta(hours=24)

    total_users = (await session.execute(select(func.count(User.id)))).scalar_one()
    dau = (
        await session.execute(select(func.count(User.id)).where(User.last_active >= day_ago))
    ).scalar_one()
    premium_users = (
        await session.execute(select(func.count(User.id)).where(User.is_premium.is_(True)))
    ).scalar_one()
    total_tracks = (await session.execute(select(func.count(Track.id)))).scalar_one()
    total_cache = (await session.execute(select(func.count(UrlCache.url_hash)))).scalar_one()

    total_requests = (await session.execute(select(func.count(RecognitionRequest.id)))).scalar_one()
    done_requests = (
        await session.execute(
            select(func.count(RecognitionRequest.id)).where(RecognitionRequest.status == "done")
        )
    ).scalar_one()
    not_found_requests = (
        await session.execute(
            select(func.count(RecognitionRequest.id)).where(RecognitionRequest.status == "not_found")
        )
    ).scalar_one()
    error_requests = (
        await session.execute(
            select(func.count(RecognitionRequest.id)).where(RecognitionRequest.status == "error")
        )
    ).scalar_one()

    avg_duration = (
        await session.execute(
            select(func.avg(RecognitionRequest.duration_ms)).where(
                RecognitionRequest.duration_ms.is_not(None)
            )
        )
    ).scalar_one()

    method_rows = (
        await session.execute(
            select(RecognitionRequest.method, func.count(RecognitionRequest.id))
            .where(RecognitionRequest.method.is_not(None))
            .group_by(RecognitionRequest.method)
        )
    ).all()
    methods = {m: int(c) for m, c in method_rows if m}

    source_rows = (
        await session.execute(
            select(RecognitionRequest.source, func.count(RecognitionRequest.id)).group_by(
                RecognitionRequest.source
            )
        )
    ).all()
    sources = {s: int(c) for s, c in source_rows if s}

    success_rate = round((done_requests / total_requests) * 100, 1) if total_requests else 0.0

    return {
        "total_users": int(total_users),
        "dau": int(dau),
        "premium_users": int(premium_users),
        "total_tracks": int(total_tracks),
        "total_cache": int(total_cache),
        "total_requests": int(total_requests),
        "done_requests": int(done_requests),
        "not_found_requests": int(not_found_requests),
        "error_requests": int(error_requests),
        "success_rate": success_rate,
        "avg_duration_ms": int(avg_duration or 0),
        "methods": methods,
        "sources": sources,
    }
