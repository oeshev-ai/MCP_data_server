"""Настройки сервера: пути резолвятся от корня проекта, а не от cwd."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


def resolve_project_path(value: str | Path) -> Path:
    """Превращает относительный путь в абсолютный от корня репозитория."""
    path = Path(value)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


class Settings(BaseSettings):
    """Переменные окружения и значения по умолчанию из ТЗ."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    docs_dir: Path = Path("data/docs")
    db_path: Path = Path("database/company.db")
    cache_db_path: Path = Path("database/cache.db")
    cache_ttl_seconds: int = 600
    exchange_api_base_url: str = "https://open.er-api.com/v6"
    http_timeout: float = 10
    log_level: str = "INFO"
    mcp_transport: Literal["stdio", "streamable-http"] = "stdio"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8000

    @field_validator("docs_dir", "db_path", "cache_db_path", mode="before")
    @classmethod
    def _coerce_path(cls, value: str | Path) -> Path:
        return Path(value)

    @field_validator("cache_ttl_seconds")
    @classmethod
    def _non_negative_ttl(cls, value: int) -> int:
        if value < 0:
            raise ValueError("CACHE_TTL_SECONDS must be greater than or equal to 0")
        return value

    @field_validator("mcp_host")
    @classmethod
    def _non_empty_host(cls, value: str) -> str:
        host = value.strip()
        if not host:
            raise ValueError("MCP_HOST must be a non-empty string")
        return host

    @field_validator("mcp_port")
    @classmethod
    def _valid_port(cls, value: int) -> int:
        if not 1 <= value <= 65535:
            raise ValueError("MCP_PORT must be in 1..65535")
        return value

    @field_validator("http_timeout")
    @classmethod
    def _positive_timeout(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("HTTP_TIMEOUT must be greater than 0")
        return value

    @field_validator("log_level")
    @classmethod
    def _valid_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in ALLOWED_LOG_LEVELS:
            allowed = ", ".join(sorted(ALLOWED_LOG_LEVELS))
            raise ValueError(f"LOG_LEVEL must be one of: {allowed}")
        return level

    def model_post_init(self, __context: object) -> None:
        object.__setattr__(self, "docs_dir", resolve_project_path(self.docs_dir))
        object.__setattr__(self, "db_path", resolve_project_path(self.db_path))
        object.__setattr__(self, "cache_db_path", resolve_project_path(self.cache_db_path))
        object.__setattr__(
            self,
            "exchange_api_base_url",
            self.exchange_api_base_url.rstrip("/"),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Кэшированный экземпляр настроек на процесс."""
    return Settings()
