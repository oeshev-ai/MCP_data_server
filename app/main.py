"""Точка входа: python -m app.main (stdio или streamable-http)."""

from __future__ import annotations

import logging
import sys

from pydantic import ValidationError

from app.config import get_settings
from app.logging_conf import setup_logging
from server.mcp_server import build_server

logger = logging.getLogger(__name__)


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def ensure_runtime_dependencies() -> None:
    """Проверяет наличие БД и каталога документов до старта протокола."""
    settings = get_settings()

    if not settings.db_path.is_file():
        _fail(
            f"База данных не найдена: {settings.db_path}\n"
            "Сначала выполните инициализацию: python -m database.seed"
        )

    if not settings.docs_dir.is_dir():
        _fail(
            f"Каталог документов не найден: {settings.docs_dir}\n"
            "Проверьте переменную DOCS_DIR и наличие папки data/docs."
        )


def main() -> None:
    try:
        settings = get_settings()
    except ValidationError as exc:
        _fail(f"Некорректные настройки окружения:\n{exc}")
    setup_logging(settings.log_level)
    ensure_runtime_dependencies()
    logger.info(
        "Starting company-data MCP server (docs=%s, db=%s, transport=%s)",
        settings.docs_dir,
        settings.db_path,
        settings.mcp_transport,
    )
    mcp = build_server(settings)
    if settings.mcp_transport == "streamable-http":
        print(
            f"Serving on http://{settings.mcp_host}:{settings.mcp_port}/mcp",
            file=sys.stderr,
        )
    mcp.run(transport=settings.mcp_transport)


if __name__ == "__main__":
    main()
