"""Arq worker settings and lifecycle hooks."""

from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from arq.connections import RedisSettings
import structlog

from app.config import get_settings
from app.db.session import close_db, init_db
from app.logging_setup import setup_logging
from app.services.cache import RedisService
from app.workers.tasks import (
    download_and_send_mp3,
    process_file_request,
    process_url_request,
    run_broadcast,
)

logger = structlog.get_logger(__name__)


async def startup(ctx: dict) -> None:
    settings = get_settings()
    setup_logging(settings)
    init_db(settings.database_url)
    ctx["settings"] = settings
    ctx["redis_service"] = RedisService.from_url(settings.redis_url)
    ctx["bot"] = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    logger.info("arq_worker_started")


async def shutdown(ctx: dict) -> None:
    bot: Bot | None = ctx.get("bot")
    if bot:
        await bot.session.close()
    redis_service: RedisService | None = ctx.get("redis_service")
    if redis_service:
        await redis_service.close()
    await close_db()
    logger.info("arq_worker_stopped")


class WorkerSettings:
    """Arq worker entrypoint: `arq app.workers.worker.WorkerSettings`."""

    functions = [
        process_url_request,
        process_file_request,
        download_and_send_mp3,
        run_broadcast,
    ]
    on_startup = startup
    on_shutdown = shutdown
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 10
    job_timeout = 180
