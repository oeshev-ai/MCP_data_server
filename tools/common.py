"""Общие хелперы инструментов: логирование вызовов и доступ к SQLite."""

from __future__ import annotations

import functools
import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, TypeVar

from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel

from app.config import get_settings

logger = logging.getLogger("tools")

F = TypeVar("F", bound=Callable[..., Any])


def fold_text(value: str) -> str:
    """Нормализация для поиска: регистр и ё/е не различаются."""
    return value.lower().replace("ё", "е")


def _result_size(result: Any) -> int:
    if isinstance(result, BaseModel):
        payload = result.model_dump(mode="json")
    else:
        payload = result
    try:
        return len(json.dumps(payload, ensure_ascii=False, default=str))
    except TypeError:
        return len(str(payload))


def log_tool(fn: F) -> F:
    """Логирует имя, аргументы, длительность и размер результата в stderr."""

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        bound = kwargs if not args else {"args": args, **kwargs}
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            if isinstance(exc, ToolError):
                logger.warning(
                    "tool=%s args=%s failed duration_ms=%.1f error=%s",
                    fn.__name__,
                    bound,
                    elapsed_ms,
                    exc,
                )
            else:
                logger.exception(
                    "tool=%s args=%s failed duration_ms=%.1f",
                    fn.__name__,
                    bound,
                    elapsed_ms,
                )
            raise
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "tool=%s args=%s duration_ms=%.1f result_size=%s",
            fn.__name__,
            bound,
            elapsed_ms,
            _result_size(result),
        )
        return result

    return wrapper  # type: ignore[return-value]


@contextmanager
def readonly_db() -> Iterator[sqlite3.Connection]:
    """Read-only соединение SQLite на один вызов инструмента."""
    db_path = get_settings().db_path
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.create_function(
        "norm_text",
        1,
        lambda value: None if value is None else fold_text(str(value)),
        deterministic=True,
    )
    try:
        yield conn
    finally:
        conn.close()


def clamp(value: int, minimum: int, maximum: int) -> int:
    return max(minimum, min(maximum, value))
