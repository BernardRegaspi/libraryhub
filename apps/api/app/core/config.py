from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[4]
_ENV_FILES = (_REPO_ROOT / ".env", _REPO_ROOT / "apps" / "api" / ".env")


class Settings(BaseSettings):
    """Application configuration from environment variables."""

    model_config = SettingsConfigDict(
        env_file=_ENV_FILES,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Library Hub"
    environment: str = Field(default="development", validation_alias="APP_ENV")
    log_level: str = "INFO"
    api_v1_prefix: str = "/api/v1"

    database_url: str = Field(
        default="postgresql+psycopg://libraryhub:libraryhub_dev@localhost:5432/libraryhub",
        validation_alias="DATABASE_URL",
    )

    redis_url: str | None = Field(default=None, validation_alias="REDIS_URL")

    koha_base_url: str | None = Field(default=None, validation_alias="KOHA_BASE_URL")
    koha_api_username: str | None = Field(default=None, validation_alias="KOHA_API_USERNAME")
    koha_api_password: str | None = Field(default=None, validation_alias="KOHA_API_PASSWORD")
    koha_client_id: str | None = Field(default=None, validation_alias="KOHA_CLIENT_ID")
    koha_client_secret: str | None = Field(default=None, validation_alias="KOHA_CLIENT_SECRET")
    koha_opac_url: str | None = Field(default=None, validation_alias="KOHA_OPAC_URL")
    koha_api_timeout: float = Field(default=15, validation_alias="KOHA_API_TIMEOUT")
    bootstrap_koha_patron_id: str = Field(
        default="",
        validation_alias="LIBRARYHUB_BOOTSTRAP_KOHA_PATRON_ID",
    )
    koha_student_categories: str = Field(
        default="",
        validation_alias="KOHA_STUDENT_CATEGORIES",
    )

    attendance_debounce_seconds: int = Field(
        default=3, validation_alias="ATTENDANCE_DEBOUNCE_SECONDS"
    )
    attendance_stale_after_hours: int = Field(
        default=12, validation_alias="ATTENDANCE_STALE_AFTER_HOURS"
    )
    attendance_kiosk_session_hours: int = Field(
        default=14, validation_alias="ATTENDANCE_KIOSK_SESSION_HOURS"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()