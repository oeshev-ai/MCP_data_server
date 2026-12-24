"""Инструмент курсов валют через внешний REST API."""

from __future__ import annotations

import logging
import re
import time
from typing import Annotated, Any
from urllib.parse import urlparse

import requests
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import BaseModel, Field

from app.config import get_settings
from database import cache
from tools.common import log_tool

logger = logging.getLogger("tools.currency")

CURRENCY_RE = re.compile(r"^[A-Za-z]{3}$")
USER_AGENT = "TechFlow-company-data-mcp/1.0"
CONNECT_TIMEOUT = 3.05
RETRY_BACKOFF_SECONDS = 0.2


class ExchangeRates(BaseModel):
    base: str
    date: str
    rates: dict[str, float]
    source: str
    cached: bool = False
    stale: bool = False


def _normalize_code(code: str, field_name: str) -> str:
    value = code.strip().upper()
    if not CURRENCY_RE.fullmatch(value):
        raise ToolError(f"Invalid {field_name}: expected 3 latin letters, got {code!r}")
    return value


def _request_rates(base: str) -> dict[str, Any]:
    settings = get_settings()
    url = f"{settings.exchange_api_base_url}/latest/{base}"
    timeout = (CONNECT_TIMEOUT, settings.http_timeout)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    last_error: Exception | None = None
    with requests.Session() as session:
        session.headers.update(headers)
        for attempt in range(2):
            try:
                response = session.get(url, timeout=timeout)
                response.raise_for_status()
                payload = response.json()
                if not isinstance(payload, dict):
                    raise ToolError("Exchange API unavailable: invalid JSON payload")
                return payload
            except ToolError:
                raise
            except (requests.Timeout, requests.ConnectionError) as exc:
                last_error = exc
                logger.warning("Exchange API attempt %s failed: %s", attempt + 1, exc)
                if attempt == 0:
                    time.sleep(RETRY_BACKOFF_SECONDS)
                continue
            except requests.HTTPError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                if status >= 500:
                    last_error = exc
                    logger.warning("Exchange API attempt %s failed: %s", attempt + 1, exc)
                    if attempt == 0:
                        time.sleep(RETRY_BACKOFF_SECONDS)
                    continue
                raise ToolError(f"Exchange API unavailable: {exc}") from exc
            except requests.RequestException as exc:
                raise ToolError(f"Exchange API unavailable: {exc}") from exc
            except ValueError as exc:
                raise ToolError(f"Exchange API unavailable: invalid JSON ({exc})") from exc

    raise ToolError(f"Exchange API unavailable: {last_error}")


def _cache_enabled() -> bool:
    return get_settings().cache_ttl_seconds > 0


def _read_cache(base: str) -> tuple[dict[str, Any], bool] | None:
    """Возвращает (payload, fresh) либо None, если кэша нет или чтение сломалось."""
    if not _cache_enabled():
        return None
    try:
        entry = cache.read_entry(base)
    except Exception as exc:
        logger.warning("Currency cache read failed: %s", exc)
        return None
    if entry is None:
        return None
    payload, fetched_at = entry
    fresh = cache.is_fresh(fetched_at, get_settings().cache_ttl_seconds)
    return payload, fresh


def _write_cache(base: str, payload: dict[str, Any]) -> None:
    if not _cache_enabled():
        return
    try:
        cache.write_entry(base, payload)
    except Exception as exc:
        logger.warning("Currency cache write failed: %s", exc)


def _filter_rates(
    source_rates: dict[str, Any],
    filtered_symbols: list[str] | None,
) -> dict[str, float]:
    rates: dict[str, float] = {}
    if filtered_symbols is not None:
        missing = [symbol for symbol in filtered_symbols if symbol not in source_rates]
        if missing:
            raise ToolError(f"Unknown currency symbols: {', '.join(missing)}")
        for symbol in filtered_symbols:
            rates[symbol] = float(source_rates[symbol])
        return rates
    for key, value in source_rates.items():
        rates[str(key)] = float(value)
    return rates


def _cached_payload_usable(payload: dict[str, Any]) -> bool:
    raw_rates = payload.get("rates")
    if not isinstance(raw_rates, dict) or not raw_rates:
        return False
    try:
        for value in raw_rates.values():
            float(value)
    except (TypeError, ValueError):
        return False
    return True


def _from_cached_payload(
    payload: dict[str, Any],
    filtered_symbols: list[str] | None,
    *,
    stale: bool,
) -> ExchangeRates:
    raw_rates = payload.get("rates")
    if not isinstance(raw_rates, dict) or not raw_rates:
        raise ToolError("Exchange API unavailable: missing rates")
    return ExchangeRates(
        base=str(payload.get("base") or ""),
        date=str(payload.get("date") or ""),
        rates=_filter_rates(raw_rates, filtered_symbols),
        source=str(payload.get("source") or "exchange-api"),
        cached=True,
        stale=stale,
    )


@log_tool
def get_exchange_rates(
    base: Annotated[
        str,
        Field(description="Базовая валюта ISO 4217, три латинские буквы"),
    ] = "USD",
    symbols: Annotated[
        list[str] | None,
        Field(description="Список котируемых валют; если не задан — все доступные курсы"),
    ] = None,
) -> ExchangeRates:
    """Запрашивает актуальные курсы валют относительно base через open.er-api.com.

    Используйте, когда нужно пересчитать прайс или суммы в рублях, евро и других
    валютах. Поддерживает RUB. При сетевой ошибке выполняется один повтор.
    """
    base_code = _normalize_code(base, "base currency")

    filtered_symbols: list[str] | None = None
    if symbols is not None:
        if not symbols:
            raise ToolError("symbols must contain at least one currency code")
        if len(symbols) > 20:
            raise ToolError("symbols must contain at most 20 currency codes")
        filtered_symbols = [_normalize_code(item, "symbol") for item in symbols]

    cached_entry = _read_cache(base_code)
    if cached_entry is not None:
        cached_payload, fresh = cached_entry
        if fresh:
            if _cached_payload_usable(cached_payload):
                return _from_cached_payload(cached_payload, filtered_symbols, stale=False)
            logger.warning(
                "Currency cache payload unusable for base=%s, fetching from API",
                base_code,
            )
            cached_entry = None

    try:
        payload = _request_rates(base_code)
    except ToolError:
        if cached_entry is not None and _cached_payload_usable(cached_entry[0]):
            logger.warning(
                "Exchange API unavailable, returning stale cache for base=%s",
                base_code,
            )
            return _from_cached_payload(cached_entry[0], filtered_symbols, stale=True)
        stale_entry = _read_cache(base_code)
        if stale_entry is not None and _cached_payload_usable(stale_entry[0]):
            logger.warning(
                "Exchange API unavailable, returning stale cache for base=%s",
                base_code,
            )
            return _from_cached_payload(stale_entry[0], filtered_symbols, stale=True)
        raise

    if payload.get("result") != "success":
        error_type = str(payload.get("error-type") or "unknown-error")
        if error_type == "unsupported-code":
            raise ToolError(f"Unsupported base currency: {base_code}")
        raise ToolError(f"Exchange API error: {error_type}")

    raw_rates = payload.get("rates") or {}
    if not isinstance(raw_rates, dict):
        raise ToolError("Exchange API unavailable: missing rates")

    full_rates = {str(key): float(value) for key, value in raw_rates.items()}
    date = str(
        payload.get("time_last_update_utc") or payload.get("time_last_update_unix") or ""
    )
    source = urlparse(get_settings().exchange_api_base_url).hostname or "exchange-api"
    stored = {
        "base": str(payload.get("base_code") or base_code),
        "date": date,
        "rates": full_rates,
        "source": source,
    }
    _write_cache(base_code, stored)
    return ExchangeRates(
        base=stored["base"],
        date=date,
        rates=_filter_rates(full_rates, filtered_symbols),
        source=source,
        cached=False,
        stale=False,
    )


def register(mcp: FastMCP) -> None:
    mcp.tool()(get_exchange_rates)
