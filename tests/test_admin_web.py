"""Tests for FastAPI Web Admin Panel authentication, CSRF, and Shazam workflows."""

from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.admin_web.app import create_admin_app
from app.admin_web.auth import SESSION_COOKIE_NAME, create_session_token, read_session
from app.config import Settings
from app.db.models import Base
import app.db.session as db_session


def _admin_settings() -> Settings:
    return Settings(
        bot_token="123456:TESTTOKEN_ABCDEFGHIJKLMNOP",
        admin_ids="7124501735",
        admin_secret_key="test-secret-key-for-admin-panel",
        environment="test",
    )


def test_admin_auth_csrf_and_routes(tmp_path):
    settings = _admin_settings()
    settings.ytdlp_cookies_file = str(tmp_path / "cookies.txt")
    db_file = tmp_path / "test_admin.db"

    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")

    async def _init_tables():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    import asyncio

    asyncio.run(_init_tables())
    factory = async_sessionmaker(engine, expire_on_commit=False)

    fake_redis = MagicMock()
    fake_redis.ping = AsyncMock(return_value=True)
    fake_redis.check_rate_limit = AsyncMock(return_value=True)
    fake_redis.delete_url_cache = AsyncMock()
    fake_redis.close = AsyncMock()
    fake_redis.redis = MagicMock()
    fake_redis.redis.hgetall = AsyncMock(return_value={})

    fake_arq = MagicMock()
    fake_arq.enqueue_job = AsyncMock()
    fake_arq.aclose = AsyncMock()

    with (
        patch.object(db_session, "_engine", engine),
        patch.object(db_session, "_session_factory", factory),
        patch("app.admin_web.app.init_db", return_value=factory),
        patch("app.admin_web.app.close_db", new=AsyncMock()),
        patch("app.admin_web.app.RedisService.from_url", return_value=fake_redis),
        patch("app.admin_web.app.create_pool", new=AsyncMock(return_value=fake_arq)),
    ):
        app = create_admin_app(settings)
        with TestClient(app) as client:
            # 1. Unauthenticated redirect
            r = client.get("/", follow_redirects=False)
            assert r.status_code == 303
            assert r.headers["location"].endswith("/login")

            # 2. Wrong Admin ID or non-numeric rejected
            bad_login = client.post("/login", data={"admin_id": "999999999"})
            assert bad_login.status_code == 401
            bad_login2 = client.post("/login", data={"admin_id": "admin"})
            assert bad_login2.status_code == 401

            # 3. Valid Admin ID sets cookie and allows dashboard access
            ok_login = client.post(
                "/login",
                data={"admin_id": "7124501735"},
                follow_redirects=False,
            )
            assert ok_login.status_code == 303
            assert SESSION_COOKIE_NAME in client.cookies

            dash = client.get("/")
            assert dash.status_code == 200
            assert "Tingla Admin" in dash.text

            # 4. CSRF check blocks missing token
            csrf_fail = client.post(
                "/tracks/create",
                data={"artist": "A", "title": "B", "csrf_token": "invalid"},
            )
            assert csrf_fail.status_code == 403

            # 5. Valid CSRF creates track
            token_val = client.cookies.get(SESSION_COOKIE_NAME)
            from starlette.requests import Request as StarletteRequest

            dummy_req = MagicMock(spec=StarletteRequest)
            dummy_req.cookies = {SESSION_COOKIE_NAME: token_val}
            sess = read_session(dummy_req, settings)
            assert sess is not None

            created = client.post(
                "/tracks/create",
                data={
                    "csrf_token": sess["csrf"],
                    "artist": "Shohruhxon",
                    "title": "Yoningdaman",
                    "lyrics_snippet": "yoningdaman har doim",
                },
                follow_redirects=True,
            )
            assert created.status_code == 200
            assert "Yoningdaman" in created.text

    asyncio.run(engine.dispose())
