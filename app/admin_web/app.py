"""FastAPI Web Admin Panel for Tingla Shazam Bot."""

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from arq import create_pool
from arq.connections import RedisSettings
from fastapi import FastAPI, File, Form, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import text
import structlog

from app.admin_web.auth import (
    SESSION_COOKIE_NAME,
    SESSION_MAX_AGE,
    create_session_token,
    read_session,
    require_admin_session,
    verify_admin_id,
    verify_csrf,
)
from app.config import Settings, get_settings
from app.db.repo import (
    add_channel,
    delete_cached_url,
    delete_channel,
    delete_track,
    get_dashboard_stats,
    get_request_by_id,
    list_all_channels,
    list_requests,
    list_tracks,
    list_url_cache,
    list_users,
    set_cached_url,
    set_track_tg_file_id,
    set_user_ban,
    set_user_daily_limit,
    set_user_premium,
    toggle_channel,
    update_request,
    update_track,
    upsert_track,
)
from app.db.session import close_db, get_session, init_db
from app.logging_setup import setup_logging
from app.services.cache import RedisService

logger = structlog.get_logger(__name__)
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"


def create_admin_app(custom_settings: Settings | None = None) -> FastAPI:
    settings = custom_settings or get_settings()
    setup_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(settings.database_url)
        redis_service = RedisService.from_url(settings.redis_url)
        arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        app.state.settings = settings
        app.state.redis_service = redis_service
        app.state.arq_pool = arq_pool
        logger.info("admin_web_started")
        try:
            yield
        finally:
            await arq_pool.aclose()
            await redis_service.close()
            await close_db()

    app = FastAPI(
        title="Tingla Bot Admin Panel",
        root_path=settings.admin_root_path,
        lifespan=lifespan,
    )
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    def _ctx(
        request: Request,
        session_data: dict[str, str],
        active_page: str,
        **extra: Any,
    ) -> dict[str, Any]:
        return {
            "request": request,
            "admin_user": session_data["u"],
            "csrf_token": session_data["csrf"],
            "active_page": active_page,
            "root_path": settings.admin_root_path,
            "bot_username": settings.bot_username,
            **extra,
        }

    def _redirect(path: str, msg: str = "") -> RedirectResponse:
        target = f"{settings.admin_root_path}{path}"
        if msg:
            sep = "&" if "?" in target else "?"
            target = f"{target}{sep}msg={quote_plus(msg)}"
        return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)

    # ------------------------------------------------------------------
    # Health & Auth
    # ------------------------------------------------------------------
    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        db_ok = False
        try:
            async with get_session() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
        redis_ok = await request.app.state.redis_service.ping()
        code = 200 if (db_ok and redis_ok) else 503
        return JSONResponse({"status": "ok" if code == 200 else "degraded", "db": db_ok, "redis": redis_ok}, status_code=code)

    @app.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request, error: str = "") -> Any:
        if read_session(request, settings) is not None:
            return _redirect("/")
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": error, "root_path": settings.admin_root_path},
        )

    @app.post("/login")
    async def login_submit(
        request: Request,
        admin_id: str = Form(...),
    ) -> Any:
        client_ip = request.client.host if request.client else "unknown"
        redis_service: RedisService = request.app.state.redis_service
        allowed = await redis_service.check_rate_limit(f"admin_login:{client_ip}", max_requests=8, window_seconds=60)
        if not allowed:
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Juda ko'p urinish. 1 daqiqadan so'ng qayta urining.", "root_path": settings.admin_root_path},
                status_code=429,
            )

        matched_id = verify_admin_id(admin_id, settings)
        if matched_id is None:
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Admin ID noto'g'ri! Kirish taqiqlandi.", "root_path": settings.admin_root_path},
                status_code=401,
            )

        token = create_session_token(str(matched_id), settings)
        resp = _redirect("/")
        resp.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=token,
            max_age=SESSION_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=settings.environment == "production" and settings.webhook_base_url.startswith("https://"),
        )
        return resp

    @app.post("/logout")
    async def logout(request: Request, csrf_token: str = Form(...)) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        resp = _redirect("/login")
        resp.delete_cookie(SESSION_COOKIE_NAME)
        return resp

    # ------------------------------------------------------------------
    # Dashboard
    # ------------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def dashboard(request: Request, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        async with get_session() as session:
            stats = await get_dashboard_stats(session)
            failed_reqs, _ = await list_requests(session, status="not_found", limit=8)
            err_reqs, _ = await list_requests(session, status="error", limit=5)

        redis_ok = await request.app.state.redis_service.ping()
        cookies_exists = bool(settings.ytdlp_cookies_file and Path(settings.ytdlp_cookies_file).is_file())
        health_info = {
            "redis": redis_ok,
            "cookies": cookies_exists,
            "acrcloud": settings.has_acrcloud,
            "audd": settings.has_audd,
            "shazam": settings.enable_shazam,
            "asr": settings.asr_provider,
            "spotify": settings.has_spotify,
        }
        return templates.TemplateResponse(
            request,
            "dashboard.html",
            _ctx(
                request,
                sess,
                "dashboard",
                stats=stats,
                failed_reqs=failed_reqs,
                err_reqs=err_reqs,
                health=health_info,
                msg=msg,
            ),
        )

    # ------------------------------------------------------------------
    # Requests & Manual Bind
    # ------------------------------------------------------------------
    @app.get("/requests", response_class=HTMLResponse)
    async def requests_page(
        request: Request,
        status_filter: str = "",
        source: str = "",
        method: str = "",
        page: int = 1,
        msg: str = "",
    ) -> Any:
        sess = require_admin_session(request, settings)
        limit = 30
        offset = max(0, (page - 1) * limit)
        async with get_session() as session:
            items, total = await list_requests(
                session,
                status=status_filter,
                source=source,
                method=method,
                limit=limit,
                offset=offset,
            )
        return templates.TemplateResponse(
            request,
            "requests.html",
            _ctx(
                request,
                sess,
                "requests",
                items=items,
                total=total,
                page=page,
                status_filter=status_filter,
                source=source,
                method=method,
                msg=msg,
            ),
        )

    @app.post("/requests/{req_id}/bind")
    async def bind_request_track(
        request: Request,
        req_id: int,
        csrf_token: str = Form(...),
        title: str = Form(...),
        artist: str = Form(...),
        youtube_url: str = Form(""),
        spotify_url: str = Form(""),
        lyrics_snippet: str = Form(""),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            req = await get_request_by_id(session, req_id)
            if not req:
                return _redirect("/requests", "So'rov topilmadi")
            track = await upsert_track(
                session,
                title=title.strip(),
                artist=artist.strip(),
                youtube_url=youtube_url.strip() or None,
                spotify_url=spotify_url.strip() or None,
                lyrics_snippet=lyrics_snippet.strip() or None,
            )
            await update_request(
                session,
                req.id,
                status="done",
                method="manual",
                track_id=track.id,
                confidence=1.0,
                error_message="",
            )
            if req.url_hash:
                await set_cached_url(
                    session,
                    req.url_hash,
                    track.id,
                    confidence=1.0,
                    canonical_url=req.url,
                )
        return _redirect("/requests", f"Trek #{track.id} so'rov #{req_id} ga biriktirildi va keshlandi!")

    # ------------------------------------------------------------------
    # Tracks & Uzbek Lyrics Catalog
    # ------------------------------------------------------------------
    @app.get("/tracks", response_class=HTMLResponse)
    async def tracks_page(request: Request, q: str = "", page: int = 1, msg: str = "") -> Any:
        import math

        sess = require_admin_session(request, settings)
        limit = 5
        page = max(1, page)
        offset = (page - 1) * limit
        async with get_session() as session:
            items, total = await list_tracks(session, query=q, limit=limit, offset=offset)
        total_pages = max(1, math.ceil(total / limit))
        return templates.TemplateResponse(
            request,
            "tracks.html",
            _ctx(
                request,
                sess,
                "tracks",
                items=items,
                total=total,
                q=q,
                page=page,
                total_pages=total_pages,
                msg=msg,
            ),
        )

    @app.post("/tracks/create")
    async def track_create(
        request: Request,
        csrf_token: str = Form(...),
        title: str = Form(...),
        artist: str = Form(...),
        album: str = Form(""),
        year: str = Form(""),
        isrc: str = Form(""),
        spotify_url: str = Form(""),
        youtube_url: str = Form(""),
        apple_url: str = Form(""),
        cover_url: str = Form(""),
        lyrics_snippet: str = Form(""),
        lyrics_url: str = Form(""),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        parsed_year = int(year) if year.strip().isdigit() else None
        async with get_session() as session:
            await upsert_track(
                session,
                title=title,
                artist=artist,
                album=album.strip() or None,
                year=parsed_year,
                isrc=isrc.strip() or None,
                spotify_url=spotify_url.strip() or None,
                youtube_url=youtube_url.strip() or None,
                apple_url=apple_url.strip() or None,
                cover_url=cover_url.strip() or None,
                lyrics_snippet=lyrics_snippet.strip() or None,
                lyrics_url=lyrics_url.strip() or None,
            )
        return _redirect("/tracks", "Trek bazaga qo'shildi!")

    @app.post("/tracks/{track_id}/update")
    async def track_edit(
        request: Request,
        track_id: int,
        csrf_token: str = Form(...),
        title: str = Form(...),
        artist: str = Form(...),
        youtube_url: str = Form(""),
        spotify_url: str = Form(""),
        lyrics_snippet: str = Form(""),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await update_track(
                session,
                track_id,
                title=title.strip(),
                artist=artist.strip(),
                youtube_url=youtube_url.strip() or None,
                spotify_url=spotify_url.strip() or None,
                lyrics_snippet=lyrics_snippet.strip() or None,
            )
        return _redirect("/tracks", f"Trek #{track_id} yangilandi.")

    @app.post("/tracks/{track_id}/clear-file-id")
    async def track_clear_file_id(
        request: Request, track_id: int, csrf_token: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await set_track_tg_file_id(session, track_id, None)
        return _redirect("/tracks", f"Trek #{track_id} tg_file_id tozalandi.")

    @app.post("/tracks/{track_id}/delete")
    async def track_remove(
        request: Request, track_id: int, csrf_token: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await delete_track(session, track_id)
        return _redirect("/tracks", f"Trek #{track_id} o'chirildi.")

    # ------------------------------------------------------------------
    # URL Cache
    # ------------------------------------------------------------------
    @app.get("/cache", response_class=HTMLResponse)
    async def cache_page(request: Request, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        async with get_session() as session:
            items, total = await list_url_cache(session, limit=50)
        return templates.TemplateResponse(
            request,
            "cache.html",
            _ctx(request, sess, "cache", items=items, total=total, msg=msg),
        )

    @app.post("/cache/delete")
    async def cache_remove(
        request: Request,
        csrf_token: str = Form(...),
        url_hash: str = Form(...),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await delete_cached_url(session, url_hash)
        await request.app.state.redis_service.delete_url_cache(url_hash)
        return _redirect("/cache", "Kesh yozuvi o'chirildi.")

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    @app.get("/users", response_class=HTMLResponse)
    async def users_page(request: Request, q: str = "", page: int = 1, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        limit = 30
        offset = max(0, (page - 1) * limit)
        async with get_session() as session:
            items, total = await list_users(session, query=q, limit=limit, offset=offset)
        return templates.TemplateResponse(
            request,
            "users.html",
            _ctx(request, sess, "users", items=items, total=total, q=q, page=page, msg=msg),
        )

    @app.post("/users/{user_id}/toggle-premium")
    async def user_toggle_premium(
        request: Request, user_id: int, csrf_token: str = Form(...), current: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await set_user_premium(session, user_id, current != "true")
        return _redirect("/users", f"User {user_id} premium holati o'zgartirildi.")

    @app.post("/users/{user_id}/toggle-ban")
    async def user_toggle_ban(
        request: Request, user_id: int, csrf_token: str = Form(...), current: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await set_user_ban(session, user_id, current != "true")
        return _redirect("/users", f"User {user_id} ban holati o'zgartirildi.")

    @app.post("/users/{user_id}/limit")
    async def user_set_limit(
        request: Request,
        user_id: int,
        csrf_token: str = Form(...),
        daily_limit: int = Form(...),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await set_user_daily_limit(session, user_id, daily_limit)
        return _redirect("/users", f"User {user_id} kunlik limiti {daily_limit} ga o'zgartirildi.")

    # ------------------------------------------------------------------
    # Mandatory Subscription Channels
    # ------------------------------------------------------------------
    @app.get("/channels", response_class=HTMLResponse)
    async def channels_page(request: Request, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        async with get_session() as session:
            channels = await list_all_channels(session)
        return templates.TemplateResponse(
            request,
            "channels.html",
            _ctx(request, sess, "channels", channels=channels, msg=msg),
        )

    @app.post("/channels/add")
    async def channel_add(
        request: Request,
        csrf_token: str = Form(...),
        chat_id: int = Form(...),
        title: str = Form(...),
        link: str = Form(...),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await add_channel(session, chat_id=chat_id, title=title.strip(), link=link.strip())
        return _redirect("/channels", "Kanal qo'shildi!")

    @app.post("/channels/{channel_id}/toggle")
    async def channel_toggle(
        request: Request, channel_id: int, csrf_token: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await toggle_channel(session, channel_id)
        return _redirect("/channels", "Kanal holati o'zgartirildi.")

    @app.post("/channels/{channel_id}/delete")
    async def channel_remove(
        request: Request, channel_id: int, csrf_token: str = Form(...)
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        async with get_session() as session:
            await delete_channel(session, channel_id)
        return _redirect("/channels", "Kanal o'chirildi.")

    # ------------------------------------------------------------------
    # Broadcast
    # ------------------------------------------------------------------
    @app.get("/broadcast", response_class=HTMLResponse)
    async def broadcast_page(request: Request, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        last_stats = await request.app.state.redis_service.redis.hgetall("broadcast:last")
        return templates.TemplateResponse(
            request,
            "broadcast.html",
            _ctx(request, sess, "broadcast", last_stats=last_stats, msg=msg),
        )

    @app.post("/broadcast/send")
    async def broadcast_send(
        request: Request,
        csrf_token: str = Form(...),
        text_body: str = Form(...),
        segment: str = Form("all"),
        button_text: str = Form(""),
        button_url: str = Form(""),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        if not text_body.strip():
            return _redirect("/broadcast", "Xabar matni bo'sh bo'lishi mumkin emas.")
        await request.app.state.arq_pool.enqueue_job(
            "run_broadcast",
            text=text_body.strip(),
            segment=segment,
            button_text=button_text.strip(),
            button_url=button_url.strip(),
            admin_chat_id=settings.admin_ids[0] if settings.admin_ids else None,
        )
        return _redirect("/broadcast", "Broadcast navbatga qo'yildi va yuborish boshlandi!")

    # ------------------------------------------------------------------
    # Settings & Cookies Upload
    # ------------------------------------------------------------------
    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request, msg: str = "") -> Any:
        sess = require_admin_session(request, settings)
        cookies_path = Path(settings.ytdlp_cookies_file) if settings.ytdlp_cookies_file else None
        cookies_info = {
            "path": str(cookies_path) if cookies_path else "—",
            "exists": bool(cookies_path and cookies_path.is_file()),
            "size": cookies_path.stat().st_size if (cookies_path and cookies_path.is_file()) else 0,
        }
        providers = {
            "bot_mode": settings.bot_mode,
            "acrcloud": settings.has_acrcloud,
            "audd": settings.has_audd,
            "shazam": settings.enable_shazam,
            "asr_provider": settings.asr_provider,
            "genius": bool(settings.genius_api_token),
            "musixmatch": bool(settings.musixmatch_api_key),
            "spotify": settings.has_spotify,
            "mp3_download": settings.enable_mp3_download,
            "rate_limit_per_min": settings.rate_limit_per_min,
            "default_daily_limit": settings.default_daily_limit,
        }
        return templates.TemplateResponse(
            request,
            "settings.html",
            _ctx(request, sess, "settings", cookies_info=cookies_info, providers=providers, msg=msg),
        )

    @app.post("/settings/cookies")
    async def upload_cookies(
        request: Request,
        csrf_token: str = Form(...),
        cookies_file: UploadFile = File(...),
    ) -> RedirectResponse:
        sess = require_admin_session(request, settings)
        verify_csrf(sess, csrf_token)
        content = await cookies_file.read(1024 * 1024 + 1)
        if len(content) > 1024 * 1024:
            return _redirect("/settings", "Cookies fayli 1 MB dan oshmasligi kerak.")
        target = Path(settings.ytdlp_cookies_file)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        return _redirect("/settings", f"cookies.txt yangilandi ({len(content)} bayt).")

    return app


app = create_admin_app()
