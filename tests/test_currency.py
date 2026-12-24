"""Тесты курсов валют с подменой HTTP и изолированным SQLite-кэшем."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import requests
import requests_mock
from mcp.server.fastmcp.exceptions import ToolError

from app.config import get_settings
from database import cache
from tools.currency import get_exchange_rates

SUCCESS_PAYLOAD = {
    "result": "success",
    "base_code": "USD",
    "time_last_update_utc": "Wed, 23 Dec 2026 00:02:31 +0000",
    "rates": {"USD": 1, "EUR": 0.92, "RUB": 90.1, "GBP": 0.79},
}


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CACHE_DB_PATH", str(tmp_path / "cache.db"))
    monkeypatch.setenv("CACHE_TTL_SECONDS", "600")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _url(base: str = "USD") -> str:
    return f"{get_settings().exchange_api_base_url}/latest/{base}"


def test_get_exchange_rates_success() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        result = get_exchange_rates(base="usd")
    assert result.base == "USD"
    assert result.source == "open.er-api.com"
    assert result.rates["EUR"] == 0.92
    assert result.rates["RUB"] == 90.1
    assert result.date
    assert result.cached is False
    assert result.stale is False


def test_get_exchange_rates_filters_symbols() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        result = get_exchange_rates(base="USD", symbols=["EUR", "RUB"])
    assert set(result.rates) == {"EUR", "RUB"}
    assert "GBP" not in result.rates


def test_unsupported_base_currency() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url("XXX"), json={"result": "error", "error-type": "unsupported-code"})
        with pytest.raises(ToolError, match="Unsupported base currency"):
            get_exchange_rates(base="XXX")


def test_timeout_is_tool_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.currency.time.sleep", lambda _seconds: None)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), exc=requests.Timeout)
        with pytest.raises(ToolError, match="Exchange API unavailable"):
            get_exchange_rates(base="USD")


def test_invalid_base_code() -> None:
    with pytest.raises(ToolError, match="Invalid base currency"):
        get_exchange_rates(base="US")


def test_api_error_is_not_reported_as_unsupported_currency() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json={"result": "error", "error-type": "quota-reached"})
        with pytest.raises(ToolError, match="quota-reached"):
            get_exchange_rates(base="USD")


def test_unknown_and_empty_symbols_are_errors() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        with pytest.raises(ToolError, match="Unknown currency symbols"):
            get_exchange_rates(base="USD", symbols=["EUR", "XYZ"])
        with pytest.raises(ToolError, match="at least one"):
            get_exchange_rates(base="USD", symbols=[])


def test_cache_miss_fetches_once() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        result = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 1
    assert result.cached is False
    assert result.stale is False
    assert result.rates == {"EUR": 0.92}


def test_cache_hit_skips_http() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        first = get_exchange_rates(base="USD", symbols=["EUR", "RUB"])
        second = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 1
    assert first.cached is False
    assert second.cached is True
    assert second.stale is False
    assert second.rates == {"EUR": 0.92}


def test_expired_cache_refetches(monkeypatch: pytest.MonkeyPatch) -> None:
    frozen = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)

    def _now() -> datetime:
        return frozen

    monkeypatch.setattr("database.cache.now_utc", _now)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        first = get_exchange_rates(base="USD")
        assert first.cached is False
        frozen = frozen + timedelta(seconds=601)
        second = get_exchange_rates(base="USD")
        assert mocker.call_count == 2
    assert second.cached is False
    assert second.stale is False


def test_stale_cache_when_api_down(monkeypatch: pytest.MonkeyPatch) -> None:
    frozen = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)

    def _now() -> datetime:
        return frozen

    monkeypatch.setattr("database.cache.now_utc", _now)
    monkeypatch.setattr("tools.currency.time.sleep", lambda _seconds: None)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        fresh = get_exchange_rates(base="USD", symbols=["RUB"])
        assert fresh.cached is False
        frozen = frozen + timedelta(seconds=601)
        mocker.get(_url(), exc=requests.Timeout)
        stale = get_exchange_rates(base="USD", symbols=["RUB"])
    assert stale.cached is True
    assert stale.stale is True
    assert stale.rates == {"RUB": 90.1}


def test_api_down_without_cache_is_tool_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("tools.currency.time.sleep", lambda _seconds: None)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), exc=requests.Timeout)
        with pytest.raises(ToolError, match="Exchange API unavailable"):
            get_exchange_rates(base="USD")


def test_cache_write_failure_still_returns_rates(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("database.cache.write_entry", _boom)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        result = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 1
    assert result.cached is False
    assert result.rates == {"EUR": 0.92}


def test_cache_disabled_when_ttl_zero(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CACHE_TTL_SECONDS", "0")
    get_settings.cache_clear()
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        first = get_exchange_rates(base="USD")
        second = get_exchange_rates(base="USD")
        assert mocker.call_count == 2
    assert first.cached is False
    assert second.cached is False


def test_fresh_corrupt_cache_falls_back_to_http() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        first = get_exchange_rates(base="USD", symbols=["EUR"])
        assert first.cached is False
        cache.write_entry("USD", {"base": "USD", "date": "broken"})
        second = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 2
    assert second.cached is False
    assert second.stale is False
    assert second.rates == {"EUR": 0.92}


def test_fresh_non_numeric_cache_falls_back_to_http() -> None:
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        get_exchange_rates(base="USD")
        cache.write_entry(
            "USD",
            {"base": "USD", "date": "broken", "rates": {"EUR": "n/a"}, "source": "cache"},
        )
        result = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 2
    assert result.cached is False
    assert result.rates == {"EUR": 0.92}


def test_cache_read_failure_still_fetches(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise OSError("cache unreadable")

    monkeypatch.setattr("database.cache.read_entry", _boom)
    with requests_mock.Mocker() as mocker:
        mocker.get(_url(), json=SUCCESS_PAYLOAD)
        result = get_exchange_rates(base="USD", symbols=["EUR"])
        assert mocker.call_count == 1
    assert result.cached is False
    assert result.rates == {"EUR": 0.92}
