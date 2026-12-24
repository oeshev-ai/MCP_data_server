"""SQLite-кэш ответов API курсов валют.

Файл отдельный от company.db: основная БД остаётся read-only.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

from app.config import get_settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS api_cache (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    fetched_at TEXT NOT NULL
);
"""


def now_utc() -> datetime:
    """Текущее UTC-время; тесты подменяют эту функцию вместо sleep."""
    return datetime.now(UTC)


def _connect() -> sqlite3.Connection:
    path = get_settings().cache_db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute(SCHEMA_SQL)
    return conn


def read_entry(key: str) -> tuple[dict[str, Any], datetime] | None:
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT payload, fetched_at FROM api_cache WHERE key = ?",
            (key,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    payload = json.loads(row[0])
    if not isinstance(payload, dict):
        raise ValueError("cache payload must be a JSON object")
    fetched_at = datetime.fromisoformat(row[1])
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)
    return payload, fetched_at


def write_entry(key: str, payload: dict[str, Any]) -> None:
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO api_cache (key, payload, fetched_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                payload = excluded.payload,
                fetched_at = excluded.fetched_at
            """,
            (key, json.dumps(payload, ensure_ascii=False), now_utc().isoformat()),
        )
        conn.commit()
    finally:
        conn.close()


def is_fresh(fetched_at: datetime, ttl_seconds: int) -> bool:
    if ttl_seconds <= 0:
        return False
    age = (now_utc() - fetched_at).total_seconds()
    return age < ttl_seconds
