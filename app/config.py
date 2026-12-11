"""Application configuration using Pydantic Settings."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


def _parse_int_list(value: object) -> list[int]:
    """Parse comma-separated integer IDs or lists cleanly from env vars."""
    if value is None or value == "":
        return []
    if isinstance(value, int):
        return [value]
    if isinstance(value, list):
        return [int(v) for v in value]
    if isinstance(value, str):
        return [int(item.strip()) for item in value.split(",") if item.strip()]
    raise ValueError(f"Cannot parse int list from {value!r}")


IntList = Annotated[list[int], NoDecode, BeforeValidator(_parse_int_list)]


class Settings(BaseSettings):
    """Centralized settings loaded from environment variables / .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Telegram Bot
    bot_token: str = Field(..., min_length=10)
    bot_username: str = "Tinglabot_app"
    admin_ids: IntList = Field(default_factory=list)

    # Bot mode
    bot_mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: str = ""
    webhook_path: str = "/webhook"
    webhook_secret: str = "tingla-webhook-secret"
    bot_http_host: str = "0.0.0.0"
    bot_http_port: int = 8080

    # Database & Redis
    database_url: str = "postgresql+asyncpg://tingla:tingla_pass@localhost:5432/tingla"
    redis_url: str = "redis://localhost:6379/0"

    # Web Admin Panel
    admin_username: str = "admin"
    admin_password: str = "TinglaAdmin2026!ChangeMe"
    admin_secret_key: str = "change-me-admin-secret-key-please"
    admin_host: str = "0.0.0.0"
    admin_port: int = 8000
    admin_root_path: str = ""

    # Recognition Providers
    acrcloud_host: str = ""
    acrcloud_access_key: str = ""
    acrcloud_access_secret: str = ""
    audd_api_token: str = ""
    enable_shazam: bool = True

    # ASR
    asr_provider: Literal["openai", "local", "disabled"] = "disabled"
    openai_api_key: str = ""
    whisper_local_model: str = "small"

    # Lyrics & Metadata
    genius_api_token: str = ""
    musixmatch_api_key: str = ""
    spotify_client_id: str = ""
    spotify_client_secret: str = ""

    # Downloader & Media
    ytdlp_cookies_file: str = "/app/cookies/cookies.txt"
    ytdlp_proxy: str = ""
    max_media_duration_sec: int = 900
    extract_max_seconds: int = 90
    max_download_bytes: int = 80 * 1024 * 1024
    enable_mp3_download: bool = True

    # Limits & Recognition Thresholds
    rate_limit_per_min: int = 5
    default_daily_limit: int = 10
    confidence_threshold: float = 0.6

    # Monitoring
    log_level: str = "INFO"
    sentry_dsn: str = ""
    environment: str = "production"

    @property
    def has_acrcloud(self) -> bool:
        return bool(self.acrcloud_host and self.acrcloud_access_key and self.acrcloud_access_secret)

    @property
    def has_audd(self) -> bool:
        return bool(self.audd_api_token)

    @property
    def has_spotify(self) -> bool:
        return bool(self.spotify_client_id and self.spotify_client_secret)

    @property
    def full_webhook_url(self) -> str:
        base = self.webhook_base_url.rstrip("/")
        path = self.webhook_path if self.webhook_path.startswith("/") else f"/{self.webhook_path}"
        return f"{base}{path}"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
