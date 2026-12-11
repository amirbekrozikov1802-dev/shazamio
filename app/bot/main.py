"""Telegram Bot entrypoint supporting polling (dev) and webhook (prod) modes."""

import asyncio

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import BotCommand
from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application
from aiohttp import web
from arq import create_pool
from arq.connections import RedisSettings
import structlog

from app.bot.handlers import admin, callbacks, history, link, media, search, start
from app.bot.middlewares.db_user import DbUserMiddleware
from app.bot.middlewares.subscription import SubscriptionMiddleware
from app.bot.middlewares.throttling import ThrottlingMiddleware
from app.config import Settings, get_settings
from app.db.seed import seed_initial_tracks
from app.db.session import close_db, get_session, init_db
from app.logging_setup import setup_logging
from app.services.cache import RedisService

logger = structlog.get_logger(__name__)


async def _set_bot_commands(bot: Bot) -> None:
    commands = [
        BotCommand(command="start", description="Botni ishga tushirish"),
        BotCommand(command="lang", description="Tilni tanlash / Language"),
        BotCommand(command="history", description="Oxirgi topilgan qo'shiqlar"),
        BotCommand(command="help", description="Yordam"),
        BotCommand(command="privacy", description="Maxfiylik siyosati"),
    ]
    await bot.set_my_commands(commands)


def build_dispatcher(
    settings: Settings,
    redis_service: RedisService,
    arq_pool,
) -> Dispatcher:
    dp = Dispatcher()
    dp["settings"] = settings
    dp["redis_service"] = redis_service
    dp["arq_pool"] = arq_pool

    # Outer middlewares
    dp.update.outer_middleware(DbUserMiddleware(settings))
    dp.message.middleware(ThrottlingMiddleware(redis_service, settings))
    dp.message.middleware(SubscriptionMiddleware(settings))
    dp.callback_query.middleware(SubscriptionMiddleware(settings))

    # Routers (order matters: specific commands/links/media before catch-all text search)
    dp.include_router(start.router)
    dp.include_router(history.router)
    dp.include_router(admin.router)
    dp.include_router(callbacks.router)
    dp.include_router(media.router)
    dp.include_router(link.router)
    dp.include_router(search.router)
    return dp


async def run_bot() -> None:
    settings = get_settings()
    setup_logging(settings)
    init_db(settings.database_url)
    async with get_session() as session:
        await seed_initial_tracks(session)

    redis_service = RedisService.from_url(settings.redis_url)
    arq_pool = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = build_dispatcher(settings, redis_service, arq_pool)

    try:
        await _set_bot_commands(bot)
        if settings.bot_mode == "webhook":
            await bot.set_webhook(
                url=settings.full_webhook_url,
                secret_token=settings.webhook_secret,
                drop_pending_updates=True,
            )
            app = web.Application()

            async def health(_request: web.Request) -> web.Response:
                return web.json_response({"status": "ok", "mode": "webhook"})

            app.router.add_get("/health", health)
            handler = SimpleRequestHandler(
                dispatcher=dp,
                bot=bot,
                secret_token=settings.webhook_secret,
            )
            handler.register(app, path=settings.webhook_path)
            setup_application(app, dp, bot=bot)

            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, settings.bot_http_host, settings.bot_http_port)
            await site.start()
            logger.info("bot_webhook_started", url=settings.full_webhook_url)
            await asyncio.Event().wait()
        else:
            await bot.delete_webhook(drop_pending_updates=True)
            logger.info("bot_polling_started")
            await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await arq_pool.aclose()
        await redis_service.close()
        await close_db()


if __name__ == "__main__":
    asyncio.run(run_bot())
