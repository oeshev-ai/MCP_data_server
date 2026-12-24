"""Тесты курсов валют с подменой HTTP."""

import pytest
import requests
import requests_mock
from mcp.server.fastmcp.exceptions import ToolError

from app.config import get_settings
from tools.currency import get_exchange_rates

SUCCESS_PAYLOAD = {
    "result": "success",
    "base_code": "USD",
    "time_last_update_utc": "Wed, 23 Dec 2026 00:02:31 +0000",
    "rates": {"USD": 1, "EUR": 0.92, "RUB": 90.1, "GBP": 0.79},
}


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
