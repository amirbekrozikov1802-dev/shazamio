"""Idempotent starter seed of popular Uzbek tracks for fresh deployments."""

import asyncio
from urllib.parse import quote_plus

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Track
from app.db.repo import upsert_track
from app.db.session import close_db, get_session, init_db

STARTER_TRACKS: list[tuple[str, str]] = [
    ("Sevara Nazarkhan", "Ulug'imsan Vatanim"),
    ("Sevara Nazarkhan", "Yor-Yor"),
    ("Yalla", "Uchkuduk"),
    ("Yalla", "Choyxona"),
    ("Botir Zokirov", "Ra'no"),
    ("Ozodbek Nazarbekov", "Lola"),
    ("Shohruhxon", "Yoningdaman"),
    ("Munisa Rizayeva", "Ey Samo"),
    ("Rayhon", "Yodingdami"),
    ("Ulug'bek Rahmatullayev", "Bemor"),
    ("Konsta", "Odamlar Nima Deydi"),
    ("Konsta", "Inson"),
    ("Hamdam Sobirov", "Maktabimda"),
    ("Jaloliddin Ahmadaliyev", "Yor Bizdan Ketdi"),
    ("Jahongir Otajonov", "Qaddi Baland"),
]


async def seed_initial_tracks(session: AsyncSession) -> int:
    """Populate starter catalog only if tracks table is empty. Returns number inserted."""
    count = (await session.execute(select(func.count(Track.id)))).scalar_one()
    if count > 0:
        return 0

    inserted = 0
    for artist, title in STARTER_TRACKS:
        q = quote_plus(f"{artist} - {title}")
        await upsert_track(
            session,
            title=title,
            artist=artist,
            youtube_url=f"https://www.youtube.com/results?search_query={q}",
            spotify_url=f"https://open.spotify.com/search/{q}",
        )
        inserted += 1
    return inserted


async def _main() -> None:
    init_db()
    try:
        async with get_session() as session:
            n = await seed_initial_tracks(session)
            print(f"Seeded {n} starter tracks.")
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(_main())
